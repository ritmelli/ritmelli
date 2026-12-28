import sys
import threading
from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio import live_input, messages, ring
from ritmelli.audio.device import Device, Nothing
from ritmelli.audio.effects import FilterReaderBack, FilterReaderLost
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.messages import RATE
from ritmelli.audio.ring import Chain, Layout
from ritmelli.audio.run import attach, on_event
from ritmelli.audio.sound import Sound as BaseSound
from ritmelli.audio.tuning import MIC_MAX
from ritmelli.kernel import Emit
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.ffmpeg.run import FileLoudness, decoder, waveform_decoder
from ritmelli.ports.ffmpeg.tuning import WAVE_RATE
from ritmelli.ports.onnx.downbeat import open_downbeat
from ritmelli.ports.realtime.run import above_normal, sound_thread
from ritmelli.ports.shared_memory.filter_ring import OpenedRing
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
class _Reader(messages.AudioEvent):
    opening: int
    event: FilterReaderBack | FilterReaderLost


class Sound(BaseSound):
    _openings = count()
    opening = last_target = next(_openings)
    mapping = threading.Lock()
    snapshot: Callable[[], "ReaderRing"] | None = None
    before: set[object] | None = None
    _reading: int | None = None

    def muted(self) -> bool:
        return self._lap.sharing.muted

    def answering_tone(self) -> bool:
        return bool(self._mixer.tones_taken)

    def use(self, device: Device, target: int) -> None:
        if not isinstance(device, Nothing):
            with self.mapping:
                self.opening, self.last_target = target and next(self._openings), target
                self.before = None
                if self.opening:
                    self.before = self.snapshot().baseline() if self.snapshot else set()
        super().use(device, self.opening)

    def relay(self, msg: messages.AudioEvent, post: Emit) -> None:
        if isinstance(msg, _Reader):
            with self.mapping:
                if msg.opening == self.opening:
                    post(msg.event)
        elif not isinstance(msg, messages.ReadersChanged):
            on_event(msg)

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


class ReaderRing(ring.Ring):
    counting: tuple[Sound, int] | None = None

    def track(self, sound: Sound, unmap: Callable[[], None]) -> OpenedRing:
        def close() -> None:
            with sound.mapping:
                sound.snapshot = None
                unmap()

        sound.snapshot = lambda: copy(self).freeze()
        return self, close

    def readers(self) -> tuple[int, ...]:
        if self.counting is None or self.counting[0].answering_tone():
            return ring.Ring.readers(copy(self).freeze())
        (sound, opening), self.counting = self.counting, None
        return copy(self).freeze().active(sound, opening)

    def active(self, sound: Sound, opening: int) -> tuple[int, ...]:
        rows = self._slots[self._alive()]
        seen = tuple(map(int, rows["dono"]))
        if (before := sound.before) is None or opening != sound.opening:
            return seen
        if before and before.issuperset(rows.tolist()):
            return seen
        before.clear()
        sound.reading(opening, bool(seen))
        return seen

    def freeze(self) -> "ReaderRing":
        self._slots = self._slots.copy()
        return self

    def baseline(self) -> set[object]:
        return set(self._slots.tolist())


def _ring(sound: Sound, layout: Layout) -> OpenedRing | None:
    class FilterRing(ReaderRing):
        def heartbeat(self, mute: bool, at: int | None = None) -> None:
            super().heartbeat(mute or (at is not None and sound.muted()), at)

        def target(self, value: int) -> None:
            self.counting = sound, value
            super().target(sound.last_target if value else 0)

    mapped = open_mapped(
        layout.map, layout.size, lambda memory: FilterRing(memory, layout, tick_ms)
    )
    return mapped and mapped[0].track(sound, mapped[1])


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))

    def deliver(msg: messages.AudioEvent) -> None:
        sound.relay(msg, post)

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


def started() -> bool:
    return _sound is not None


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
    opened, target = _open(sd, mic, headphones)
    _opened = opened
    _sound.use(opened.device, target)
    return opened, target


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    with _one_open:
        return _reopen(mic, headphones)
