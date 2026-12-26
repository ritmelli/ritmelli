// The filter bench: the real micfx.cpp, which a test runs block by block with no audio service and no device. The test
// names the ring and can hold the clock. bench.py is the Python side.
#define INITGUID  // with it, mmdeviceapi.h gives PKEY_AudioEndpoint_GUID its value
#include <windows.h>
#include <list>
#include <memory>
#include <string>
#include "raw_voice.h"  // of the folder of sources that build.ps1 takes, or of ../apo when that folder has none

static const wchar_t* g_ring = L"";
static const wchar_t* g_area = L"";
static const wchar_t* g_area_access = RAW_VOICE_ACCESS;
static volatile LONGLONG g_clock = -1;

static ULONGLONG BenchTickCount64() {
    const LONGLONG held = g_clock;
    return held == -1 ? GetTickCount64() : (ULONGLONG)held;
}

static void (*g_meanwhile)() = nullptr;

static LONG BenchCompareExchange(volatile LONG* at, LONG value, LONG expected) {
    const LONG found = InterlockedCompareExchange(at, value, expected);
    void (*const step)() = g_meanwhile;
    g_meanwhile = nullptr;
    if (step) {
        step();
    }
    return found;
}

#define MICFX_MAPA g_ring
#define GetTickCount64 BenchTickCount64
#undef InterlockedCompareExchange
#define InterlockedCompareExchange BenchCompareExchange
#undef RAW_VOICE_MAP
#define RAW_VOICE_MAP g_area
#define RAW_VOICE_ACCESS g_area_access
#include "micfx.cpp"  // in the folder of sources that build.ps1 takes
#undef RAW_VOICE_ACCESS

#include <audiomediatype.h>
#include <ksmedia.h>
#include <propsys.h>
#include <wrl/client.h>
#include "host.cpp"

using Microsoft::WRL::ComPtr;

struct Bench {
    std::wstring ring;
    UINT32 max_frames;
    ComPtr<IAudioMediaType> format;
    ComPtr<IAudioProcessingObject> filter;
    ComPtr<IAudioProcessingObjectConfiguration> configuration;
    ComPtr<IAudioProcessingObjectRT> realtime;
    std::wstring area;
    std::wstring area_access;
};

// A program opens the microphone: the instance opens the ring by its name, and takes a place in it when the app picked
// this microphone, unless bench_voice_only is on
extern "C" __declspec(dllexport) HRESULT bench_lock(Bench* bench) {
    APO_CONNECTION_DESCRIPTOR in = {APO_CONNECTION_BUFFER_TYPE_EXTERNAL, 0, bench->max_frames, bench->format.Get(),
                                    APO_CONNECTION_DESCRIPTOR_SIGNATURE};
    APO_CONNECTION_DESCRIPTOR out = in;
    APO_CONNECTION_DESCRIPTOR* ins = &in;
    APO_CONNECTION_DESCRIPTOR* outs = &out;
    g_ring = bench->ring.c_str();
    g_area = bench->area.c_str();
    g_area_access = bench->area_access.c_str();
    return bench->configuration->LockForProcess(1, &ins, 1, &outs);
}

// The program closes it: the instance leaves the ring and stays alive, for another bench_lock
extern "C" __declspec(dllexport) void bench_unlock(Bench* bench) {
    bench->configuration->UnlockForProcess();
}

// The instance goes with its microphone still open, and leaves the ring and the area by itself
extern "C" __declspec(dllexport) void bench_drop(Bench* bench) {
    delete bench;
}

extern "C" __declspec(dllexport) void bench_free(Bench* bench) {
    bench->configuration->UnlockForProcess();
    bench_drop(bench);
}

// Gives in `made` an instance for a microphone of this rate and channels, open as bench_lock opens it. When Windows
// refuses the format, or the filter refuses to start, returns the error and leaves nothing behind. With no
// `microphone`, the GUID as "{...}", the instance does not know which one it is on. With `host`, it is the host, with a
// fake vendor effect inside. It opens the raw voice area by the name `area`, with `access`, or the one of the header
extern "C" __declspec(dllexport) HRESULT bench_make(const wchar_t* ring, float rate, unsigned channels,
                                                    unsigned max_frames, const wchar_t* microphone, int host,
                                                    const wchar_t* area, const wchar_t* access, Bench** made) {
    WAVEFORMATEXTENSIBLE wave = {};
    wave.Format.wFormatTag = WAVE_FORMAT_EXTENSIBLE;
    wave.Format.nChannels = (WORD)channels;
    wave.Format.nSamplesPerSec = (DWORD)rate;
    wave.Format.wBitsPerSample = 32;
    wave.Format.nBlockAlign = (WORD)(4 * channels);
    wave.Format.nAvgBytesPerSec = wave.Format.nSamplesPerSec * wave.Format.nBlockAlign;
    wave.Format.cbSize = sizeof(WAVEFORMATEXTENSIBLE) - sizeof(WAVEFORMATEX);
    wave.Samples.wValidBitsPerSample = 32;
    wave.dwChannelMask = channels == 1 ? SPEAKER_FRONT_CENTER : (SPEAKER_FRONT_LEFT | SPEAKER_FRONT_RIGHT);
    wave.SubFormat = KSDATAFORMAT_SUBTYPE_IEEE_FLOAT;
    ComPtr<IAudioMediaType> format;
    const HRESULT created = CreateAudioMediaType(&wave.Format, sizeof(wave), &format);
    if (FAILED(created)) {
        return created;
    }
    ComPtr<IPropertyStore> endpoint;
    if (microphone) {
        PROPVARIANT guid = {};
        guid.vt = VT_LPWSTR;
        guid.pwszVal = const_cast<LPWSTR>(microphone);
        PSCreateMemoryPropertyStore(IID_PPV_ARGS(&endpoint));
        endpoint->SetValue(PKEY_AudioEndpoint_GUID, guid);
    }
    APOInitSystemEffects start = {};
    start.APOInit.cbSize = sizeof(start);
    start.APOInit.clsid = CLSID_MicFx;
    start.pAPOEndpointProperties = endpoint.Get();
    ComPtr<IAudioProcessingObject> filter;
    HRESULT started = host ? MakeHost(&filter) : g_fabrica.CreateInstance(nullptr, IID_PPV_ARGS(&filter));
    if (FAILED(started) || FAILED(started = filter->Initialize(sizeof(start), reinterpret_cast<BYTE*>(&start)))) {
        return started;
    }
    auto bench = std::make_unique<Bench>(Bench{ring, max_frames, format, filter});
    bench->area = area;
    bench->area_access = access ? access : RAW_VOICE_ACCESS;
    filter.As(&bench->configuration);
    filter.As(&bench->realtime);
    const HRESULT opened = bench_lock(bench.get());
    if (FAILED(opened)) {
        return opened;
    }
    *made = bench.release();
    return S_OK;
}

// Makes a filter act as on a microphone that has a host, and undoes it: it hands the raw voice to the app, takes no
// place in the ring, and leaves the rest to the host. In audiodg.exe the registry says so, when the filter starts
extern "C" __declspec(dllexport) void bench_voice_only(Bench* bench, int on) {
    static_cast<CMicFx*>(bench->filter.Get())->BancaSoVoz(on != 0);
}

// The interfaces the instance answers for, a bit for each, the first one the highest. The fake vendor has only that one
extern "C" __declspec(dllexport) unsigned bench_answers(Bench* bench) {
    const IID asked[] = {__uuidof(IApoAcousticEchoCancellation), __uuidof(IApoAcousticEchoCancellation2),
                         __uuidof(IAudioSystemEffects2), __uuidof(IAudioSystemEffects3),
                         __uuidof(IApoAuxiliaryInputConfiguration), __uuidof(IApoAuxiliaryInputRT),
                         __uuidof(IAudioProcessingObjectNotifications)};
    unsigned answers = 0;
    for (const IID& each : asked) {
        ComPtr<IUnknown> answer;
        answers = answers * 2 + SUCCEEDED(bench->filter->QueryInterface(each, &answer));
    }
    return answers;
}

// The CLSID in the registration that the instance gives Windows
extern "C" __declspec(dllexport) void bench_clsid(Bench* bench, CLSID* clsid) {
    APO_REG_PROPERTIES* registration = nullptr;
    bench->filter->GetRegistrationProperties(&registration);
    *clsid = registration->clsid;
    CoTaskMemFree(registration);
}

// One block as audiodg.exe gives it, `frames` x channels interleaved. Leaves in `frames` how many the filter says are
// valid. Gives 1 when it marks them as silence, which the next program then takes for silence whatever the samples are
extern "C" __declspec(dllexport) int bench_block(Bench* bench, float* in, float* out, unsigned* frames, int silent) {
    APO_CONNECTION_PROPERTY from = {reinterpret_cast<UINT_PTR>(in), *frames, silent ? BUFFER_SILENT : BUFFER_VALID,
                                    APO_CONNECTION_PROPERTY_SIGNATURE};
    APO_CONNECTION_PROPERTY to = {reinterpret_cast<UINT_PTR>(out), 0, BUFFER_INVALID, from.u32Signature};
    APO_CONNECTION_PROPERTY* froms = &from;
    APO_CONNECTION_PROPERTY* tos = &to;
    bench->realtime->APOProcess(1, &froms, 1, &tos);
    *frames = to.u32BufferFlags == BUFFER_INVALID ? 0 : to.u32ValidFrameCount;
    return to.u32BufferFlags == BUFFER_SILENT;
}

// What is alive: each filter, host and fake vendor, and the hook that makes the fake vendor while it is set
extern "C" __declspec(dllexport) LONG bench_alive() {
    return g_objetos + g_vendors + (g_cria_hospedado ? 1 : 0);
}

// Holds the clock of every instance at `ms`; -1 gives the real one back
extern "C" __declspec(dllexport) void bench_clock(LONGLONG ms) {
    g_clock = ms;
}

// Runs `step` once, right after the next swap of any instance, such as the one that takes its place in the ring: what
// another program does at that very moment
extern "C" __declspec(dllexport) void bench_meanwhile(void (*step)()) {
    g_meanwhile = step;
}

// The instances of bench_raw_make, which go with the bench
static std::list<RawVoiceMapped> g_raw;

// Gives in `made` an instance of the filter with this id, as the raw voice area sees one. It is closed, or open on
// `area`, plain memory of the test
extern "C" __declspec(dllexport) void bench_raw_make(unsigned id, RawVoiceArea* area, RawVoiceInstance** made) {
    g_raw.push_back({{id, area}});
    *made = &g_raw.back();
}

// One block of the microphone, which starts at `now`. The clock says `later` when the instance reads it again
extern "C" __declspec(dllexport) void bench_raw_write(RawVoiceInstance* raw, const float* voice, unsigned frames,
                                                      unsigned channels, LONGLONG now, LONGLONG later,
                                                      unsigned permission, unsigned microphone, unsigned rate) {
    raw->Write(now, [later] { return later; }, permission, microphone, rate, voice, frames, channels);
}

// What a block with a permission of 0 calls in place of Write
extern "C" __declspec(dllexport) void bench_raw_free(RawVoiceInstance* raw, LONGLONG now) {
    raw->Free(now);
}

// Who may write and who may read the area, as an instance makes it
extern "C" __declspec(dllexport) const wchar_t* bench_raw_access() {
    return RAW_VOICE_ACCESS;
}

// Opens the area of this name, as an instance does. Leaves in `area` where it is, null when it stays closed
extern "C" __declspec(dllexport) void bench_raw_open(RawVoiceInstance* raw, const wchar_t* name, const wchar_t* access,
                                                     RawVoiceArea** area) {
    static_cast<RawVoiceMapped*>(raw)->Open(name, access);
    *area = raw->area;
}

extern "C" __declspec(dllexport) void bench_raw_close(RawVoiceInstance* raw, LONGLONG now) {
    static_cast<RawVoiceMapped*>(raw)->Close(now);
}
