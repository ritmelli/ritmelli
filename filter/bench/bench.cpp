// The filter in a bench: the real micfx.cpp, which a test runs block by block with no audio service and no device. The
// test names the ring and can hold the clock. bench.py is the Python side.
#include <windows.h>
#include <string>

static const wchar_t* g_ring = L"";
static volatile LONGLONG g_clock = -1;

static ULONGLONG BenchTickCount64() {
    const LONGLONG held = g_clock;
    return held == -1 ? GetTickCount64() : (ULONGLONG)held;
}

#define MICFX_MAPA g_ring
#define GetTickCount64 BenchTickCount64
#include "../apo/micfx.cpp"

#include <audiomediatype.h>
#include <ksmedia.h>

struct Bench {
    std::wstring ring;
    UINT32 max_frames;
    IAudioMediaType* format;
    CMicFx* filter;
};

// What Windows tells an instance about its microphone in Initialize, with the GUID alone in it
class Endpoint : public IPropertyStore {
public:
    explicit Endpoint(const wchar_t* guid) : m_guid(guid) {}
    STDMETHODIMP QueryInterface(REFIID, void** ppv) override {
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return 2; }
    STDMETHODIMP_(ULONG) Release() override { return 1; }
    STDMETHODIMP GetCount(DWORD*) override { return E_NOTIMPL; }
    STDMETHODIMP GetAt(DWORD, PROPERTYKEY*) override { return E_NOTIMPL; }
    STDMETHODIMP GetValue(REFPROPERTYKEY key, PROPVARIANT* value) override {
        PropVariantInit(value);
        if (key.fmtid != PKEY_GuidDoMicrofone.fmtid || key.pid != PKEY_GuidDoMicrofone.pid) {
            return S_OK;
        }
        const size_t length = wcslen(m_guid) + 1;
        value->pwszVal = static_cast<LPWSTR>(CoTaskMemAlloc(length * sizeof(wchar_t)));
        if (!value->pwszVal) {
            return E_OUTOFMEMORY;
        }
        wcscpy_s(value->pwszVal, length, m_guid);
        value->vt = VT_LPWSTR;
        return S_OK;
    }
    STDMETHODIMP SetValue(REFPROPERTYKEY, REFPROPVARIANT) override { return E_NOTIMPL; }
    STDMETHODIMP Commit() override { return E_NOTIMPL; }

private:
    const wchar_t* m_guid;
};

// An instance for a microphone of this rate and channels, not open yet: bench_lock says whether Windows takes the
// format. With no `microphone`, the GUID as "{...}", the instance does not know which one it is on
extern "C" __declspec(dllexport) Bench* bench_make(const wchar_t* ring, float rate, unsigned channels,
                                                   unsigned max_frames, const wchar_t* microphone) {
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
    IAudioMediaType* format = nullptr;
    CreateAudioMediaType(&wave.Format, sizeof(wave), &format);
    Endpoint endpoint(microphone);
    APOInitSystemEffects start = {};
    start.APOInit.cbSize = sizeof(start);
    start.APOInit.clsid = CLSID_MicFx;
    start.pAPOEndpointProperties = microphone ? &endpoint : nullptr;
    auto* filter = new CMicFx(nullptr);
    filter->Initialize(sizeof(start), reinterpret_cast<BYTE*>(&start));
    return new Bench{ring, max_frames, format, filter};
}

// A program opens the microphone: the instance opens the ring by its name and takes a place in it
extern "C" __declspec(dllexport) HRESULT bench_lock(Bench* bench) {
    APO_CONNECTION_DESCRIPTOR in = {APO_CONNECTION_BUFFER_TYPE_EXTERNAL, 0, bench->max_frames, bench->format,
                                    APO_CONNECTION_DESCRIPTOR_SIGNATURE};
    APO_CONNECTION_DESCRIPTOR out = in;
    APO_CONNECTION_DESCRIPTOR* ins = &in;
    APO_CONNECTION_DESCRIPTOR* outs = &out;
    g_ring = bench->ring.c_str();
    return bench->filter->LockForProcess(1, &ins, 1, &outs);
}

// The program closes it: the instance leaves the ring and stays alive, for another bench_lock
extern "C" __declspec(dllexport) void bench_unlock(Bench* bench) {
    bench->filter->UnlockForProcess();
}

// One block as audiodg.exe gives it, frames x channels interleaved. Gives 1 when the filter marks what comes out as
// silence, which the next program then takes for silence whatever the samples are
extern "C" __declspec(dllexport) int bench_block(Bench* bench, float* in, float* out, unsigned frames, int silent) {
    APO_CONNECTION_PROPERTY from = {reinterpret_cast<UINT_PTR>(in), frames, silent ? BUFFER_SILENT : BUFFER_VALID,
                                    APO_CONNECTION_PROPERTY_SIGNATURE};
    APO_CONNECTION_PROPERTY to = {reinterpret_cast<UINT_PTR>(out), 0, BUFFER_VALID, APO_CONNECTION_PROPERTY_SIGNATURE};
    APO_CONNECTION_PROPERTY* froms = &from;
    APO_CONNECTION_PROPERTY* tos = &to;
    bench->filter->APOProcess(1, &froms, 1, &tos);
    return to.u32BufferFlags == BUFFER_SILENT;
}

extern "C" __declspec(dllexport) void bench_free(Bench* bench) {
    bench->filter->UnlockForProcess();
    bench->filter->m_interno.Release();
    bench->format->Release();
    delete bench;
}

// Holds the clock of every instance at `ms`; -1 gives the real one back
extern "C" __declspec(dllexport) void bench_clock(LONGLONG ms) {
    g_clock = ms;
}
