// The raw voice area: the memory where the filter gives the raw voice of the microphone, mono and at the rate of the
// microphone, to a process that may only read it. Outside C++, the layout comes from ../abi/raw_voice.layout.json. A
// change of the layout takes a new RAW_VOICE_VERSION and a new name for the map: a process with the layout of before
// can still have the map open.
//
// Block n is blocks[n % RAW_VOICE_BLOCKS], and its frame i is samples[(start + i) % RAW_VOICE_SAMPLES]. No block is
// longer than RAW_VOICE_SAMPLES / 4 frames. The filter writes the samples and the block, then a barrier, then written,
// and only then starts the next block. It waits for nobody, and may be in the middle of the next block, whose size
// nobody can know yet. So who copied block n reads written again, and only after that reads the newest block, which is
// written - 1 by this second reading, from the area and not from a copy made before. The copy of n is kept only if
// written - n < RAW_VOICE_BLOCKS and the newest block ends at most RAW_VOICE_SAMPLES / 2 frames after the start of n.
//
// One instance of the filter writes at a time, the owner, by the rule of voz_dono in ../apo/anel.h: another one takes
// the place when it is free, or when the owner has not beaten for longer than RAW_VOICE_BEAT_MS. An owner frees the
// place when the voice permission is 0 or the app picks another microphone, so that nobody takes an owner that is only
// muted for one that stopped. It frees it between two blocks, never inside one, so who takes a free place writes at
// once, and by a compare and swap that wins only while the place is still its own. An owner that stopped beating may
// still be inside a block, so who takes the place from it waits: it reads GetTickCount64 again after the take, and
// until more than RAW_VOICE_BEAT_MS have passed since that reading it only beats. In this wait it writes no block and
// does not free the place, not even to close. An old owner that stays stopped inside a block for longer than the wait
// can still write over a block of the new one, and the test above can keep that copy: no rule here prevents it. An
// instance that does not know its microphone never writes here.
#pragma once
#include <stdint.h>

#include <atomic>
#include <cmath>
#include <type_traits>

#define RAW_VOICE_MAP L"Global\\RitmelliRawVoice1"
#define RAW_VOICE_MAGIC 0x57415252u  // "RRAW"
#define RAW_VOICE_VERSION 1u
#define RAW_VOICE_BLOCKS 64u
#define RAW_VOICE_SAMPLES 32768u  // 0.68 s at 48 kHz
#define RAW_VOICE_BEAT_MS 500u

struct RawVoiceBlock {
    int64_t start;        // its first frame, counted from the first one ever written to the area
    int64_t beat;         // GetTickCount64 as the filter wrote it
    uint32_t permission;  // the voice permission it was written under, never 0
    uint32_t microphone;  // MicFxHash of the microphone it came from
    uint32_t rate;        // frames per second
    uint32_t frames;      // up to RAW_VOICE_SAMPLES / 4
};

struct RawVoiceArea {
    uint32_t magic;  // written last, after a barrier: until then the area is not ready
    uint32_t version;
    volatile uint32_t owner;  // the id of the instance that writes, 0 for none
    uint32_t reserved;        // the 4 bytes before owner_beat, named so that describe.cpp finds no hidden gap
    volatile int64_t owner_beat;  // GetTickCount64 of the last beat of the owner, with a block or in its wait
    RawVoiceBlock blocks[RAW_VOICE_BLOCKS];
    float samples[RAW_VOICE_SAMPLES];
    volatile int64_t written;  // blocks ever written to the area, by any owner
};

// The core: what an instance of the filter does with the area in real time. It has no Windows, and runs on any memory.

// A field that two instances, or the filter and the app, use at the same time
template <typename T>
static inline volatile std::atomic<std::remove_volatile_t<T>>& RawVoiceShared(T& field) {
    using Shared = std::atomic<std::remove_volatile_t<T>>;
    static_assert(sizeof(Shared) == sizeof(T) && Shared::is_always_lock_free, "a plain field of the layout");
    return reinterpret_cast<volatile Shared&>(field);
}

// One instance of the filter, for its whole life and not only while it has the area: one that loses it in its wait
// leaves its id there, and goes on with that wait when it has the area again
struct RawVoiceInstance {
    const uint32_t id;                // never 0, and of no other instance
    RawVoiceArea* area = nullptr;     // null while it has none
    int64_t waits_until = INT64_MIN;  // the last ms of its wait, by the rule at the top. A free place gives none

    // Writes one block of the microphone, `frames` x `channels` interleaved, as mono. `now` is GetTickCount64 at the
    // start of the block, and `clock` reads it again. It never allocates, locks, sleeps or logs. It writes nothing with
    // no area, for a block of no frames or of more than RAW_VOICE_SAMPLES / 4, or while another instance owns the area,
    // and in the wait only the beat. The oldest block and the samples under the new one are gone before `written` says
    // so.
    template <typename Clock>
    void Write(int64_t now, Clock clock, uint32_t permission, uint32_t microphone, uint32_t rate, const float* voice,
               uint32_t frames, uint32_t channels) {
        if (!area || frames == 0 || frames > RAW_VOICE_SAMPLES / 4) {
            return;
        }
        uint32_t holder = RawVoiceShared(area->owner).load();
        if (holder != id && holder != 0 && area->owner_beat >= now - RAW_VOICE_BEAT_MS) {
            return;
        }
        area->owner_beat = now;  // before the swap: whoever finds the new owner must not find the old beat
        if (holder != id) {
            if (!RawVoiceShared(area->owner).compare_exchange_strong(holder, id)) {
                return;
            }
            waits_until = holder == 0 ? INT64_MIN : (int64_t)clock() + RAW_VOICE_BEAT_MS;
        }
        if (now <= waits_until) {
            return;
        }
        const uint64_t written = RawVoiceShared(area->written).load();
        const RawVoiceBlock& last = area->blocks[(written - 1) % RAW_VOICE_BLOCKS];
        const uint64_t start = (uint64_t)last.start + last.frames;
        area->blocks[written % RAW_VOICE_BLOCKS] = {(int64_t)start, now, permission, microphone, rate, frames};
        for (uint32_t i = 0; i < frames; i++) {
            float sum = 0.0f;
            for (uint32_t c = 0; c < channels; c++) {
                sum += voice[i * channels + c];
            }
            const float mean = sum / (float)channels;
            area->samples[(start + i) % RAW_VOICE_SAMPLES] = std::isfinite(mean) ? mean : 0.0f;
        }
        RawVoiceShared(area->written).store(written + 1);  // last, and with a barrier: a block counts once it is whole
    }

    // Frees the place, so that the next instance writes at once. The filter calls it in place of Write, in each block
    // with a permission of 0 or while the app has another microphone picked, and before it leaves the area. In the wait
    // it does not free: it only beats, as Write does, or another instance would take this one for a stopped owner and
    // wait all over again. It does nothing when another instance has the place
    void Free(int64_t now) {
        uint32_t owner = id;
        if (area && now > waits_until) {
            RawVoiceShared(area->owner).compare_exchange_strong(owner, 0);
        } else if (area && RawVoiceShared(area->owner).load() == id) {
            area->owner_beat = now;
        }
    }
};

#ifdef _WIN32
// The shell: the area as a map of Windows
#include <windows.h>
#include <sddl.h>

// Only the system and the local service, which runs audiodg.exe, write. The person logged on reads. Nobody else has a
// right here, not even an administrator
static const wchar_t RAW_VOICE_ACCESS[] = L"D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GR;;;IU)";

// An instance and its map
struct RawVoiceMapped : RawVoiceInstance {
    HANDLE map = nullptr;

    // Never in real time, and only while closed. On any failure the area stays closed, and the sound goes on
    void Open(const wchar_t* name, const wchar_t* access) {
        SECURITY_ATTRIBUTES security = {sizeof(security), nullptr, FALSE};
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(access, SDDL_REVISION_1,
                                                                  &security.lpSecurityDescriptor, nullptr)) {
            return;
        }
        map = CreateFileMappingW(INVALID_HANDLE_VALUE, &security, PAGE_READWRITE, 0, sizeof(RawVoiceArea), name);
        const bool found = GetLastError() == ERROR_ALREADY_EXISTS;
        LocalFree(security.lpSecurityDescriptor);
        if (map && (!found || MadeByAService(map))) {
            area = static_cast<RawVoiceArea*>(MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(RawVoiceArea)));
        }
        if (area) {
            area->version = RAW_VOICE_VERSION;
            RawVoiceShared(area->magic).store(RAW_VOICE_MAGIC);  // last, and with a barrier
        } else {
            Close(0);
        }
    }

    // Never in real time. It gives the place back as Free does at `now`: in the wait, it only beats. A second close
    // does nothing
    void Close(int64_t now) {
        Free(now);
        if (area) {
            UnmapViewOfFile(area);
        }
        if (map) {
            CloseHandle(map);
        }
        area = nullptr;
        map = nullptr;
    }

    // Another program may have made a map of this name first, with an access of its own
    static bool MadeByAService(HANDLE found) {
        alignas(SECURITY_DESCRIPTOR) BYTE security[SECURITY_DESCRIPTOR_MIN_LENGTH + SECURITY_MAX_SID_SIZE];
        DWORD size = 0;
        PSID owner = nullptr;
        BOOL defaulted = FALSE;
        return GetKernelObjectSecurity(found, OWNER_SECURITY_INFORMATION, security, sizeof(security), &size) &&
               GetSecurityDescriptorOwner(security, &owner, &defaulted) && owner &&
               (IsWellKnownSid(owner, WinLocalSystemSid) || IsWellKnownSid(owner, WinLocalServiceSid));
    }
};
#endif
