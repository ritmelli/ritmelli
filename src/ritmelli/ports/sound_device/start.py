import sys
import threading
from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio import live_input
from ritmelli.audio.device import Device, Nothing
from ritmelli.audio.effects import FilterReaderBack, FilterReaderLost
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.messages import RATE, AudioEvent, ReadersChanged
from ritmelli.audio.ring import Chain, Layout, Ring
from ritmelli.audio.run import attach, on_event
from ritmelli.audio.sound import Sound as BaseSound
from ritmelli.audio.tuning import MIC_MAX
from ritmelli.kernel import Emit
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.ffmpeg.run import FileLoudness, decoder, waveform_decoder
from ritmelli.ports.ffmpeg.tuning import WAVE_RATE
from ritmelli.ports.onnx.downbeat import open_downbeat
from ritmelli.ports.realtime.run import above_normal, sound_thread
from ritmelli.ports.shared_memory.run import open_mapped, tick_ms
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesNotOpened,
    DevicesOpenedAtStart,
    MicChecked,
)
from ritmelli.ports.sound_device.rescan import rescan
from ritmelli.ports.sound_device.wasapi import Opened, open_devices, target_of_mic
from ritmelli.ports.sound_device.watch import watch
from ritmelli.ports.voice_dll.run import voice_dll
from ritmelli.ports.win_volume.run import Devices, devices, start_volume


@dataclass(frozen=True)
class _Reader(AudioEvent):
    opening: int
    event: FilterReaderBack | FilterReaderLost


class Sound(BaseSound):
    _openings = count()
    opening = last_target = next(_openings)
    mapping = threading.Lock()
    snapshot: Callable[[], "_FilterRing"] | None = None
    before: set[object] | None = None
    ignored: frozenset[int] = frozenset()
    present = False
    _reading: int | None = None
    returned: int | None = None

    def use(self, device: Device, target: int) -> None:
        if not isinstance(device, Nothing):
            self.opening, self.last_target = target and next(self._openings), target
            self.capture()
        super().use(device, self.opening)

    def muted(self) -> bool:
        return self._lap.sharing.muted

    def before_input(self) -> frozenset[int]:
        with self.mapping:
            known = frozenset[int]()
            if self.opening and self.snapshot:
                current = self.snapshot()
                current.active(self.opening)
                known = current.owners() - self.ignored
            self.before = None
            return known

    def capture(self, known: frozenset[int] | None = None) -> None:
        with self.mapping:
            current = self.snapshot() if self.opening and self.snapshot else None
            self.ignored = frozenset()
            if current and known is not None:
                self.ignored = current.owners() - known
            self.before = current.rows() if current else set()

    def reading(self, opening: int, active: bool) -> None:
        if active != (opening == self._reading):
            self._reading = opening if active else None
            event = FilterReaderBack() if active else FilterReaderLost()
            self._outbox.append(_Reader(opening, event))


class SoundSetup(NamedTuple):
    mic: str
    headphones: str | None
    ffmpeg: Path
    layout: Path
    m1_log: Path | None
    downbeat: Path | None
    journal: Path | None


LIVE_INPUT = r"Local\RitmelliLiveInput"
one_mic_setup = threading.Lock()
_one_open = threading.Lock()
_opened: Opened | None = None
_sound: Sound | None = None


def open_live() -> tuple[LiveInput, Callable[[], None]] | None:
    return open_mapped(LIVE_INPUT, live_input.SIZE, LiveInput)


def _active_mic() -> str | None:
    return None if _opened is None else _opened.mic


def _open(sd: Any, mic: str, headphones: str | None) -> tuple[Opened, int]:
    opened = open_devices(sd, mic, headphones, int(MIC_MAX))
    try:
        return opened, target_of_mic(opened.mic)
    except Exception:
        opened.close()
        raise


def report_filter(post: Emit, mic: str, target: int) -> None:
    filtered = target != 0
    print(f"microphone {mic!a}: filter ready: {filtered}")
    post(MicChecked(mic, filtered))


def _open_headphones_again(listed: Devices) -> None:
    with _one_open:
        output = None if _opened is None else _opened.output
        if output is None or one_mic_setup.locked():
            return
        try:
            output.open_again(listed.outputs)
        except Exception as error:
            import sounddevice as sd

            refused = isinstance(error, sd.PortAudioError)
            diagnostics.fault(error, "watch", expected=refused)


def chain_of() -> Callable[[bytes], Chain | str]:
    dll = voice_dll()
    if dll is None:
        print("voice effect: no voz.dll, so only the filter runs it", file=sys.stderr)
        return lambda _preset: "missing"

    def chain(preset: bytes) -> Chain | str:
        made = dll.chain(preset, RATE)
        return f"refused {made}" if isinstance(made, int) else made

    return chain


class _FilterRing(Ring):
    _opening: int | None = None

    def __init__(self, memory: NDArray[np.uint8], layout: Layout, sound: Sound) -> None:
        super().__init__(memory, layout, tick_ms)
        self._sound = sound

    def freeze(self) -> "_FilterRing":
        self._slots = self._slots.copy()
        return self

    def owners(self) -> frozenset[int]:
        return frozenset(map(int, self._slots["dono"])) - {0}

    def rows(self) -> set[object]:
        return set(self._slots.tolist())

    def active(self, opening: int | None) -> tuple[int, ...]:
        sound = self._sound
        before = sound.before
        rows = self._slots[self._alive()]
        seen = tuple(map(int, rows["dono"]))
        if not opening or before is None:
            return seen
        if opening != sound.opening or before is not sound.before:
            return seen
        present = not sound.ignored.issuperset(seen)
        if before and before.issuperset(rows.tolist()):
            sound.present &= present
            return seen
        before.clear()
        previous, sound.present = sound.present, present
        if _opened is not None:
            sound.reading(opening, present)
        elif present and not previous:
            sound.returned = opening
        return seen

    def heartbeat(self, mute: bool, at: int | None = None) -> None:
        super().heartbeat(mute or (at is not None and self._sound.muted()), at)

    def target(self, value: int) -> None:
        self._opening = value
        super().target(self._sound.last_target if value else 0)

    def readers(self) -> tuple[int, ...]:
        current, self._opening = self._opening, None
        return copy(self).freeze().active(current)


def _ring(sound: Sound, layout: Layout) -> tuple[Ring, Callable[[], None]] | None:
    mapped = open_mapped(
        layout.map, layout.size, lambda memory: _FilterRing(memory, layout, sound)
    )
    if mapped is None:
        return None
    ring, unmap = mapped
    sound.snapshot = lambda: copy(ring).freeze()

    def close() -> None:
        with sound.mapping:
            sound.snapshot = None
            unmap()

    return ring, close


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))

    def deliver(event: AudioEvent) -> None:
        if isinstance(event, _Reader):
            if event.opening == sound.opening:
                post(event.event)
                if _opened is None:
                    sound.reading(event.opening, False)
            return
        if isinstance(event, ReadersChanged):
            return
        on_event(event)

    sound = _sound = Sound(
        lambda: _ring(sound, layout),
        chain_of(),
        decoder(setup.ffmpeg),
        waveform_decoder(setup.ffmpeg),
        int(WAVE_RATE),
        sound_thread,
        deliver,
        setup.m1_log,
        setup.journal,
        open_live=open_live,
    )
    import sounddevice as sd

    try:
        opened, target = _open(sd, setup.mic, setup.headphones)
    except Exception as error:
        diagnostics.fault(error, "devices_at_start")
        post(DevicesNotOpened(str(error)))
    else:
        _opened = opened
        sound.use(opened.device, target)
        post(DevicesOpenedAtStart(opened.mic, opened.headphones))
        report_filter(post, opened.mic, target)
    loudness = FileLoudness(setup.ffmpeg)
    attach(sound, post, loudness.measure)
    sound.downbeat = open_downbeat(setup.downbeat)
    sound.start()
    analysis.use(setup.ffmpeg, setup.downbeat)
    stop_volume = start_volume(_active_mic, post)
    stop_watch = watch(
        devices,
        lambda listed: post(DeviceListChanged(*listed)),
        _open_headphones_again,
    )

    def stop() -> None:
        global _opened, _sound
        stop_watch()
        stop_volume()
        sound.stop()
        loudness.stop()
        analysis.close()
        closing, _opened, _sound = _opened, None, None
        if closing is not None:
            closing.close()

    return stop


def started() -> Sound | None:
    return _sound


def _reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    global _opened
    if _sound is None:
        raise RuntimeError("the sound is not started")
    _sound.use(Nothing(), 0)
    old, _opened = _opened, None
    if old is not None:
        old.close()
    import sounddevice as sd

    rescan(sd)
    known = _sound.before_input()
    try:
        opened, target = _open(sd, mic, headphones)
    except Exception:
        _sound.capture(known)
        raise
    _opened = opened
    _sound.use(opened.device, target)
    return opened, target


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    with _one_open:
        return _reopen(mic, headphones)
