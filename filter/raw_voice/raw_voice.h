// The raw voice area: the memory where the filter gives the raw voice of the microphone, mono and at the rate of the
// microphone, to a process that may only read it. Outside C++, the layout comes from ../abi/raw_voice.layout.json. A
// change of the layout takes a new RAW_VOICE_VERSION and a new name for the map: a process with the layout of before
// can still have the map open.
//
// Block n is blocks[n % RAW_VOICE_BLOCKS], and its frame i is samples[(start + i) % RAW_VOICE_SAMPLES]. The filter
// writes the samples and the block, then a barrier, then written. It waits for nobody, and may be in the middle of the
// next block, whose size nobody can know yet. So who copied block n reads written again, and keeps the copy only if
// written - n < RAW_VOICE_BLOCKS and the newest block, written - 1, ends at most RAW_VOICE_SAMPLES / 2 frames after the
// start of n. That is enough while no block is longer than RAW_VOICE_SAMPLES / 2 frames.
//
// One instance of the filter writes at a time, the owner, by the rule of voz_dono in ../apo/anel.h: another one takes
// the place when it is free, or when the owner has not beaten for longer than RAW_VOICE_BEAT_MS. An instance that does
// not know its microphone never writes here.
#pragma once
#include <stdint.h>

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
    uint32_t frames;      // up to RAW_VOICE_SAMPLES
};

struct RawVoiceArea {
    uint32_t magic;  // written last, after a barrier: until then the area is not ready
    uint32_t version;
    volatile uint32_t owner;  // the id of the instance that writes, 0 for none
    uint32_t reserved;        // the 4 bytes before owner_beat, named so that describe.cpp finds no hidden gap
    volatile int64_t owner_beat;  // GetTickCount64 of the last block of the owner
    RawVoiceBlock blocks[RAW_VOICE_BLOCKS];
    float samples[RAW_VOICE_SAMPLES];
    volatile int64_t written;  // blocks ever written to the area, by any owner
};
