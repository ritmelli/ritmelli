import json
import math
import sys
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, NamedTuple, Protocol, Self

import numpy as np
from numpy.typing import DTypeLike, NDArray

from ritmelli import diagnostics
from ritmelli.audio.core.meters import Headroom, Laps, Levels
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.core.voice import To48k
from ritmelli.audio.device import Device, NoMicrophone, Nothing
from ritmelli.audio.effects import NO_FILTER
from ritmelli.audio.live_input import LiveInput, OpenLive
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    AudioEvent,
    ByApp,
    ChainFailed,
    DryOut,
    MicRate,
    Preset,
    PresetTaken,
    ReadersChanged,
    RingFailed,
    ToneTaken,
)
from ritmelli.audio.tuning import (
    CATCH_UP_S,
    HEADROOM_BLOCKS,
    LAP_SLEEP_S,
    MIC_MAX,
    RING_RETRY_S,
    VOICE_ALIVE_S,
    VOICE_TRACK_MAX,
    VOICE_TRACK_REFILL,
)

RING: dict[str, DTypeLike] = {
    "magia": "<u4",
    "versao": "<u4",
    "escrito": "<i8",
    "sem_voz": "<u4",
    "batida_app": "<i8",
    "alvo": "<u4",
    "voz_taxa": "<u4",
    "voz_escrito": "<i8",
    "fx_escrito": "<i8",
    "preset_seq": "<u4",
    "preset_n": "<u4",
    "preset_feito": "<u4",
    "preset_erro": "<u4",
    "pista_ligada": "<u4",
    "pista_escrito": "<i8",
    "pista_batida": "<i8",
    "pista_inicio": "<i8",
    "voz_dono": "<u4",
    "voz_batida": "<i8",
    "pista_reservado": "<u4",
}
READER: dict[str, DTypeLike] = {
    "lido": "<i8",
    "batida": "<i8",
    "dono": "<u4",
    "taxa": "<u4",
    "ep": "<u4",
}
RESAMPLER_TAPS = 128
RESAMPLER_PHASES = 1024


def laid_out(struct: Any, kinds: dict[str, DTypeLike]) -> np.dtype[np.void]:
    fields = {field["name"]: field for field in struct["fields"]}
    for name, kind in kinds.items():
        offset = fields[name]["offset"]
        size = fields[name]["size"]
        wanted = np.dtype(kind).itemsize
        if size != wanted:
            raise ValueError(
                f"{name}: {size} bytes in the layout, the sound reads {wanted}"
            )
        if wanted == 8 and offset % 8:
            raise ValueError(f"{name}: at byte {offset}, off a multiple of 8")
    return np.dtype(
        {
            "names": list(kinds),
            "formats": list(kinds.values()),
            "offsets": [fields[name]["offset"] for name in kinds],
            "itemsize": struct["size"],
        }
    )


@dataclass
class Layout:
    map: str
    magic: int
    version: int
    size: int
    constants: dict[str, int]
    ring: np.dtype[np.void]

    @classmethod
    def parse(cls, text: str) -> Self:
        data = json.loads(text)
        numbers: dict[str, int] = data["constants"]
        reader = laid_out(data["MicFxLeitor"], READER)
        frames = (numbers["MICFX_QUADROS"], numbers["MICFX_CANAIS"])
        vectors: dict[str, DTypeLike] = {
            "leitor": (reader, numbers["MICFX_LEITORES"]),
            "dados": ("<f4", frames),
            "voz": ("<f4", numbers["MICFX_VOZ_QUADROS"]),
            "voz_fx": ("<f4", numbers["MICFX_VOZ_QUADROS"]),
            "preset": ("u1", numbers["MICFX_PRESET_BYTES"]),
            "pista": ("<f4", (numbers["MICFX_PISTA_QUADROS"], numbers["MICFX_CANAIS"])),
            "pista_lido": ("<i8", numbers["MICFX_LEITORES"]),
        }
        ring = laid_out(data["MicFxAnel"], RING | vectors)
        return cls(
            data["map"], data["magic"], data["version"], ring.itemsize, numbers, ring
        )


class RawLook(NamedTuple):
    """One look at the raw voice. In the ring, `source` changes each time a copy of the
    filter on the target opens, closes or takes over the voice. With `stranger`, one
    that does not know its microphone may write it. Not `whole`, the filter may have
    written over part of `pcm`, or counted back, or `pcm` has two rates. In its own
    area, `source` is only the copy of the filter that owns it, or 0 for none."""

    permission: int
    target: int
    app_ms: int
    voice_ms: int
    source: tuple[int, ...]
    stranger: bool
    whole: bool
    rate: int
    pcm: NDArray[np.float32]


class Ring:
    def __init__(
        self, memory: NDArray[np.uint8], layout: Layout, now_ms: Callable[[], int]
    ) -> None:
        record = memory.view(layout.ring)
        magic = int(record["magia"][0])
        version = int(record["versao"][0])
        if magic != layout.magic or version != layout.version:
            raise ValueError(
                f"the ring has magic {magic:#x} and version {version},"
                f" the layout {layout.magic:#x} and {layout.version}"
            )
        self._written: NDArray[np.int64] = record["escrito"]
        self._heartbeat: NDArray[np.int64] = record["batida_app"]
        self._mute: NDArray[np.uint32] = record["sem_voz"]
        self._target: NDArray[np.uint32] = record["alvo"]
        self._data: NDArray[np.float32] = record["dados"][0]
        self._slots: NDArray[np.void] = record["leitor"][0]
        self._voice: NDArray[np.float32] = record["voz"][0]
        self._voice_written: NDArray[np.int64] = record["voz_escrito"]
        self._voice_rate: NDArray[np.uint32] = record["voz_taxa"]
        self._voice_at = int(self._voice_written[0])
        self._voice_owner: NDArray[np.uint32] = record["voz_dono"]
        self._voice_heartbeat: NDArray[np.int64] = record["voz_batida"]
        self._permission: NDArray[np.uint32] = record["pista_reservado"]
        self._voice_fx: NDArray[np.float32] = record["voz_fx"][0]
        self._fx_written: NDArray[np.int64] = record["fx_escrito"]
        self._fx_at = int(self._fx_written[0])
        self._seq: NDArray[np.uint32] = record["preset_seq"]
        self._preset: NDArray[np.uint8] = record["preset"][0]
        self._preset_size: NDArray[np.uint32] = record["preset_n"]
        self._preset_done: NDArray[np.uint32] = record["preset_feito"]
        self._preset_error: NDArray[np.uint32] = record["preset_erro"]
        self._beat_ms = layout.constants["MICFX_BATIDA_MS"]
        self._voice_track: NDArray[np.float32] = record["pista"][0]
        self._voice_track_on: NDArray[np.uint32] = record["pista_ligada"]
        self._voice_track_written: NDArray[np.int64] = record["pista_escrito"]
        self._voice_track_heartbeat: NDArray[np.int64] = record["pista_batida"]
        self._voice_track_start: NDArray[np.int64] = record["pista_inicio"]
        self._voice_track_read: NDArray[np.int64] = record["pista_lido"][0]
        self._voice_track_at = int(self._voice_track_written[0])
        self._voice_track_beat_ms = layout.constants["MICFX_PISTA_MS"]
        self._now_ms = now_ms

    def readers(self) -> tuple[int, ...]:
        return tuple(int(self._slots[index]["dono"]) for index in self._alive())

    def queued(self) -> int:
        written = self._written[0]
        played = [
            slot["lido"] + held_by_the_filter(int(slot["taxa"]))
            for slot in self._slots[self._alive()]
        ]
        return int(written - min([written, *played]))

    def write(self, block: NDArray[np.float32]) -> int:
        frames = len(self._data)
        written = int(self._written[0])
        oldest = min([written, *self._slots[self._alive()]["lido"]])
        count = max(0, min(len(block), int(oldest) + frames - written))
        start = written % frames
        first = min(count, frames - start)
        self._data[start : start + first] = block[:first]
        self._data[: count - first] = block[first:count]
        self._written[0] += count
        return count

    def heartbeat(self, mute: bool) -> None:
        self._heartbeat[0] = self._now_ms()
        self._mute[0] = mute

    def target(self, value: int) -> None:
        self._target[0] = value

    def voice_permission(self) -> int:
        return int(self._permission[0])

    def session_voice(self, permission: int) -> None:
        self._permission[0] = permission

    def raw_voice(self) -> RawLook:
        """What each side writes last is read first: new sound never comes with an
        older owner, nor a new heartbeat of the app with an older permission."""
        start, end = self._voice_at, int(self._voice_written[0])
        rate, voice_beat = self.voice_rate(), int(self._voice_heartbeat[0])
        app_beat, permission = int(self._heartbeat[0]), self.voice_permission()
        target, owner = int(self._target[0]), int(self._voice_owner[0])
        pcm = np.concatenate((self._voice[:0], *between(self._voice, start, end)))
        written, now = int(self._voice_written[0]), self._now_ms()
        self._voice_at, slots = end, self._slots
        marks = [int(s["dono"] or s["batida"]) for s in slots if s["ep"] == target]
        live = [s["ep"] for s in slots if self._beats(s, now)]
        return RawLook(
            permission,
            target,
            app_ms=now - app_beat,
            voice_ms=now - voice_beat,
            source=(owner, *marks),
            stranger=0 in live or len(live) == len(slots),
            whole=start <= end <= written <= start + len(self._voice) // 2,
            rate=rate,
            pcm=pcm,
        )

    def voice(self) -> tuple[tuple[NDArray[np.float32], ...], int]:
        start, self._voice_at = self._voice_at, int(self._voice_written[0])
        return between(self._voice, start, self._voice_at), self.voice_rate()

    def voice_fx(self) -> tuple[NDArray[np.float32], ...]:
        start, self._fx_at = self._fx_at, int(self._fx_written[0])
        return between(self._voice_fx, start, self._fx_at)

    def voice_rate(self) -> int:
        return int(self._voice_rate[0])

    def preset(self, data: bytes) -> int:
        if len(data) > len(self._preset):
            raise ValueError(
                f"a preset of {len(data)} bytes, the ring takes {len(self._preset)}"
            )
        seq = int(self._seq[0])
        seq += seq & 1
        self._seq[0] = (seq + 1) & 0xFFFFFFFF
        self._preset[: len(data)] = np.frombuffer(data, np.uint8)
        self._preset_size[0] = len(data)
        self._seq[0] = seq = (seq + 2) & 0xFFFFFFFF or 2
        return seq

    def preset_state(self) -> tuple[int, int]:
        return int(self._preset_done[0]), int(self._preset_error[0])

    def voice_track_on(self, on: bool) -> None:
        self.voice_track_heartbeat()
        if on and not self._voice_track_on[0]:
            self._voice_track_start[0] = self._voice_track_written[0]
        self._voice_track_on[0] = on

    def voice_track_heartbeat(self) -> None:
        self._voice_track_heartbeat[0] = self._now_ms()

    def voice_track_write(self, samples: NDArray[np.float32]) -> int:
        frames = len(self._voice_track)
        kept = samples[-frames:]
        count = len(kept)
        start = int(self._voice_track_written[0]) % frames
        first = min(count, frames - start)
        self._voice_track[start : start + first] = kept[:first, None]
        self._voice_track[: count - first] = kept[first:, None]
        self.voice_track_heartbeat()
        self._voice_track_written[0] += count
        return count

    def voice_track_queued(self) -> int:
        read = [
            self._voice_track_read[index]
            for index in self._alive()
            if self._voice_track_read[index] >= 0
        ]
        return int(self._voice_track_written[0] - min(read)) if read else 0

    def voice_track(self) -> NDArray[np.float32]:
        start = self._voice_track_at
        self._voice_track_at = int(self._voice_track_written[0])
        views = between(self._voice_track, start, self._voice_track_at)
        return np.concatenate((self._voice_track[:0], *views)).mean(axis=1)

    def voice_track_alive(self) -> bool:
        beat = int(self._voice_track_heartbeat[0])
        return bool(self._voice_track_on[0]) and (
            self._now_ms() - beat < self._voice_track_beat_ms
        )

    def _alive(self) -> list[int]:
        now, target = self._now_ms(), self._target[0]
        return [
            index
            for index, slot in enumerate(self._slots)
            if self._beats(slot, now) and slot["ep"] in (target, 0)
        ]

    def _beats(self, slot: Any, now: int) -> bool:
        return bool(slot["dono"] and now - slot["batida"] <= self._beat_ms)


def between(
    voice: NDArray[np.float32], start: int, end: int
) -> tuple[NDArray[np.float32], ...]:
    frames = len(voice)
    if end <= start or end - start > frames:
        return ()
    first = start % frames
    head = voice[first : first + end - start]
    tail = voice[: end - start - len(head)]
    return (head, tail) if len(tail) else (head,)


def held_by_the_filter(rate: int) -> int:
    if rate in (0, RATE):
        return 0
    if rate // math.gcd(rate, RATE) > RESAMPLER_PHASES:
        return 1
    return math.ceil(RESAMPLER_TAPS / min(1.0, rate / RATE) / 4) * 4 - 1


def target_of(guid: str) -> int:
    value = 2166136261
    for char in guid.lower():
        value = ((value ^ ord(char)) * 16777619) & 0xFFFFFFFF
    return value or 1


class Chain(Protocol):
    def process(self, block: NDArray[np.float32]) -> bool: ...

    def close(self) -> None: ...


class Sharing(NamedTuple):
    on: bool = False
    muted: bool = False
    closings: int = 0


class Lap:
    def __init__(
        self,
        open_ring: Callable[[], tuple[Ring, Callable[[], None]] | None],
        mixer: Mixer,
        levels: Levels,
        laps: Laps,
        headroom: Headroom,
        outbox: deque[AudioEvent],
        state: Callable[[], str],
        chain_of: Callable[[bytes], Chain | str],
        open_live: OpenLive = lambda: None,
    ) -> None:
        self.port: tuple[Device, int] = (Nothing(), 0)
        self.sharing = Sharing()
        self._shared: tuple[int, int] | None = None
        self._permission = 0
        self._open_ring = open_ring
        self._open_live = open_live
        self._live: tuple[LiveInput, Callable[[], None]] | None = None
        self._live_retry_at = -math.inf
        self._live_reported = False
        self._chain_of = chain_of
        self._chain: Chain | None = None
        self._kept: Preset | None = None
        self._by_app: ByApp = "none"
        self._voice_by_app = False
        self._mixer = mixer
        self._levels = levels
        self._laps = laps
        self._headroom = headroom
        self._outbox = outbox
        self._state = state
        self._opened: tuple[Ring, Callable[[], None]] | None = None
        self._retry_at = -math.inf
        self._quiet_until = -math.inf
        self._top: float | None = None
        self._due = 0.0
        self.readers = 0
        self._served: tuple[int, ...] = ()
        self._to48k = To48k(int(MIC_MAX) * BLOCK)
        self._voice = np.zeros(int(VOICE_TRACK_MAX) * BLOCK + BLOCK, np.float32)
        self._voice_in = 0
        self._voice_out = 0
        self._dry = True
        self._voice_track_alive = False
        self._voiced = -math.inf
        self._said: tuple[int, int] | None = None
        self._fx_to48k = To48k(int(MIC_MAX) * BLOCK)
        self._aimed: int | None = None
        self._asked: tuple[Preset, int] | None = None
        self._fx_on = False

    def run(self, now: float) -> None:
        began = time.perf_counter()
        lap = 0.0 if self._top is None else now - self._top
        self._top = now
        self._laps.add(lap)
        device, target = self.port
        try:
            self._connect_live(now)
            ring = self._ring(now)
            if ring is not None:
                ring.target(target)
                self._answer(ring, target)
                self._share(ring, target)
                ring.heartbeat(self._mixer.mute or self._voice_by_app)
                self._listen(ring, target, now)
            else:
                self._answer_alone()
            self._answer_tones()
            self._fallback(device, now)
            if ring is None:
                self._by_clock(now, device)
                return
            readers = ring.readers()
            if not readers:
                self._by_clock(now, device)
                return
            count = len(readers)
            self._recount(count)
            queued = ring.queued()
            if readers == self._served and self._headroom.seen(queued):
                db = 20 * math.log10(max(self._levels.now["out"], 1e-6))
                lap_ms = max(lap, time.perf_counter() - began) * 1000
                self._outbox.append(DryOut(now, lap_ms, self._state(), count, db))
            for _ in range(int(HEADROOM_BLOCKS)):
                if queued > (HEADROOM_BLOCKS - 1) * BLOCK:
                    break
                ring.write(self._block(device))
                self._answer_tones()
                queued = ring.queued()
            self._served = readers
            self._due = now + BLOCK / RATE
        except Exception as error:
            self._fail(now, error)

    @property
    def ring(self) -> bool:
        return self._opened is not None

    @property
    def began(self) -> float:
        return -math.inf if self._top is None else self._top

    def close(self) -> None:
        live, self._live = self._live, None
        if live is not None:
            live[1]()
        if self._opened is not None:
            ring, close_ring = self._opened
            ring.session_voice(0)
            ring.heartbeat(False)
            ring.target(0)
            close_ring()

    def _connect_live(self, now: float) -> None:
        if self._live is None and now >= self._live_retry_at:
            self._live_retry_at = now + RING_RETRY_S
            try:
                self._live = self._open_live()
            except ValueError as error:
                if not self._live_reported:
                    print(error, file=sys.stderr)
                    self._live_reported = True

    def _ring(self, now: float) -> Ring | None:
        if self._opened is None and now >= self._retry_at:
            self._retry_at = now + RING_RETRY_S
            self._opened = self._open_ring()
            if self._opened is not None:
                found = self._opened[0].voice_permission()
                self._permission = max(self._permission, found)
        return None if self._opened is None else self._opened[0]

    def _share(self, ring: Ring, target: int) -> None:
        on, muted, closings = self.sharing
        shared = (closings, target) if on and not muted and target else None
        if shared not in (None, self._shared):
            self._permission = self._permission % 0xFFFFFFFF + 1
        self._shared = shared
        ring.session_voice(0 if shared is None else self._permission)

    def _take(self) -> tuple[Preset, ByApp] | None:
        preset, self._mixer.preset = self._mixer.preset, None
        if preset is None:
            return None
        if self._chain is not None:
            self._chain.close()
        made = self._chain_of(preset.app) if preset.app else None
        self._chain = None if isinstance(made, str) else made
        by_app = "chain" if self._chain else "missing" if made == "missing" else "none"
        self._by_app = by_app
        return preset, by_app

    def _answer_alone(self) -> None:
        taken = self._take()
        if taken is not None:
            preset, by_app = taken
            if by_app != "chain":
                preset, self._by_app = replace(preset, data=b""), "none"
            self._kept = preset
            self._outbox.append(PresetTaken(preset.token, NO_FILTER, by_app))

    def _answer(self, ring: Ring, target: int) -> None:
        if target != self._aimed:
            self._aimed, self._asked, self._fx_on = target, None, False
        taken = self._take()
        preset, self._kept = self._kept if taken is None else taken[0], None
        if preset is not None:
            self._asked, self._fx_on = (preset, ring.preset(preset.data)), False
            self._voice_by_app = False
        if self._asked is None:
            return
        asked, seq = self._asked
        done, error = ring.preset_state()
        if done == seq:
            by_app = self._by_app if error or not asked.data else "none"
            self._asked, self._fx_on = None, bool(asked.data) and not error
            self._voice_by_app = by_app == "chain"
            self._outbox.append(PresetTaken(asked.token, error, by_app))

    def _answer_tones(self) -> None:
        tones = self._mixer.tones_taken
        if tones:
            count = 0 if self._opened is None else len(self._opened[0].readers())
            self._outbox.extend(ToneTaken(token, count) for token in tones)
            tones.clear()

    def _listen(self, ring: Ring, target: int, now: float) -> None:
        views, hz = ring.voice()
        fx = ring.voice_fx()
        voice_track = ring.voice_track()
        self._voice_track_alive = ring.voice_track_alive()
        if views:
            self._voiced = now
            if not (self._fx_on or self._voice_track_alive):
                self._keep_raw_voice(self._to48k(views, hz))
        if self._voice_track_alive:
            self._keep_voice(voice_track)
        elif fx and self._fx_on:
            self._keep_voice(self._fx_to48k(fx, hz))
        if hz and (target, hz) != self._said:
            self._said = (target, hz)
            self._outbox.append(MicRate(hz))

    def _fallback(self, device: Device, now: float) -> None:
        while (block := device.voice()) is not None:
            if now - self._voiced >= VOICE_ALIVE_S and not (
                self._voice_track_alive or (self.ring and self._fx_on)
            ):
                self._keep_raw_voice(block)

    def _keep_raw_voice(self, block: NDArray[np.float32]) -> None:
        if self._chain is not None and (self._voice_by_app or not self.ring):
            if not self._chain.process(block):
                self._chain.close()
                self._chain, self._voice_by_app = None, False
                self._outbox.append(ChainFailed())
        self._keep_voice(block)

    def _keep_voice(self, samples: NDArray[np.float32]) -> None:
        most = VOICE_TRACK_MAX if self._voice_track_alive else MIC_MAX
        end = self._voice_in + len(samples)
        newest = (end // BLOCK - int(most)) * BLOCK
        kept = samples[max(0, newest - self._voice_in) :]
        size, count = len(self._voice), len(kept)
        start = (end - count) % size
        first = min(count, size - start)
        self._voice[start : start + first] = kept[:first]
        self._voice[: count - first] = kept[first:]
        self._voice_in = end
        self._voice_out = max(self._voice_out, newest)

    def _voice_block(self) -> NDArray[np.float32] | None:
        refilling = self._voice_track_alive and self._dry
        wanted = VOICE_TRACK_REFILL if refilling else 1
        self._dry = self._voice_in - self._voice_out < wanted * BLOCK
        if self._dry:
            return None
        start = self._voice_out % len(self._voice)
        self._voice_out += BLOCK
        return self._voice[start : start + BLOCK]

    def _by_clock(self, now: float, device: Device) -> None:
        self._recount(0)
        self._served = ()
        if now - self._due > CATCH_UP_S:
            self._due = now
        while now >= self._due:
            self._block(device)
            self._answer_tones()
            self._due += BLOCK / RATE

    def _block(self, device: Device) -> NDArray[np.float32]:
        if self._live is not None:
            self._mixer.live(self._live[0].take(BLOCK))
        monitored = not isinstance(device, NoMicrophone)
        self._mixer.voice(self._voice_block(), self._voice_by_app, monitored)
        game, headphones = self._mixer.render()
        if headphones is not None:
            device.headphones(headphones)
        return game

    def _recount(self, count: int) -> None:
        if count != self.readers:
            self.readers = count
            self._outbox.append(ReadersChanged(count))

    def _fail(self, now: float, error: Exception) -> None:
        opened, self._opened = self._opened, None
        if opened is not None:
            opened[1]()
        self._said = self._aimed = self._shared = None
        self._voice_track_alive = False
        self._retry_at = now + RING_RETRY_S
        if now >= self._quiet_until:
            self._quiet_until = self._retry_at
            fault = diagnostics.described(error, "lap")
            self._outbox.append(RingFailed(str(error), fault))


def loop(lap: Lap, running: Callable[[], bool]) -> None:
    while running():
        lap.run(time.perf_counter())
        time.sleep(LAP_SLEEP_S)
    lap.close()
