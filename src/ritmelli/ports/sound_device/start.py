import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio import live_input
from ritmelli.audio.device import Nothing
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
from ritmelli.ports.sound_device.tuning import PRESET_AGAIN_MS, PRESET_ASKS
from ritmelli.ports.sound_device.wasapi import Opened, open_devices, target_of_mic
from ritmelli.ports.sound_device.watch import watch
from ritmelli.ports.voice_dll.run import voice_dll
from ritmelli.ports.win_volume.run import Devices, devices, start_volume


@dataclass(frozen=True)
class _Reader(AudioEvent):
    opening: Opened | None
    event: FilterReaderBack | FilterReaderLost


class Sound(BaseSound):
    last_target = 0
    snapshot: Callable[[], None] | None = None
    _reading: Opened | None = None

    def reading(self, opening: Opened | None) -> None:
        if opening is not self._reading:
            event = FilterReaderLost() if opening is None else FilterReaderBack()
            self._outbox.append(_Reader(opening or self._reading, event))
            self._reading = opening


class SoundSetup(NamedTuple):
    mic: str
    headphones: str | None
    ffmpeg: Path
    layout: Path
    m1_log: Path | None
    downbeat: Path | None
    journal: Path | None


LIVE_INPUT = r"Local\RitmelliLiveInput"
TARGET_WHILE_CLOSED = -1
one_mic_setup = threading.Lock()
_one_open = threading.Lock()
_mapping = threading.Lock()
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


def deliver(event: AudioEvent, post: Emit) -> None:
    if isinstance(event, _Reader):
        opening = _opened
        if opening is event.opening:
            post(event.event)
        elif opening is None and isinstance(event.event, FilterReaderBack):
            post(event.event)
            post(FilterReaderLost())
    elif not isinstance(event, ReadersChanged):
        on_event(event)


class _PresetRing(Ring):
    _request: tuple[int, ...] = ()

    def preset(self, data: bytes) -> int:
        self._request = super().preset(data), self._now_ms(), 1
        return self._request[0]

    def preset_state(self) -> tuple[int, int]:
        done, error = super().preset_state()
        first, sent, asks = self._request
        if done == self._seq[0]:
            return first, error
        now = self._now_ms()
        if asks < PRESET_ASKS and now - sent >= PRESET_AGAIN_MS:
            self._request = first, now, asks + 1
            super().preset(bytes(self._preset[: self._preset_size[0]]))
        return done, error


def _ring(sound: Sound, layout: Layout) -> tuple[Ring, Callable[[], None]] | None:
    class _RingOfEachOpening(_PresetRing):
        _lap: tuple[Opened | None, set[object] | None] | None = None
        _seen: tuple[int, ...] | None = None
        _there: set[object] | None = None

        def snapshot(self) -> None:
            self._there = set(self._slots.tolist())

        def target(self, value: int) -> None:
            super().target(sound.last_target)
            self._lap = (_opened, self._there) if value > 0 else None
            self._seen = None

        def readers(self) -> tuple[int, ...]:
            if self._seen is None:
                slots = self._slots[self._alive()]
                self._seen = tuple(map(int, slots["dono"]))
                if self._lap is not None:
                    opening, before = self._lap
                    if before:
                        if before.issuperset(slots.tolist()):
                            return self._seen
                        before.clear()
                    sound.reading(opening if self._seen else None)
            return self._seen

    mapped = open_mapped(
        layout.map,
        layout.size,
        lambda memory: _RingOfEachOpening(memory, layout, tick_ms),
    )
    if mapped is None:
        return None
    ring, unmap = mapped
    sound.snapshot = ring.snapshot

    def close() -> None:
        with _mapping:
            sound.snapshot = None
        unmap()

    return ring, close


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))
    sound = _sound = Sound(
        lambda: _ring(sound, layout),
        chain_of(),
        decoder(setup.ffmpeg),
        waveform_decoder(setup.ffmpeg),
        int(WAVE_RATE),
        sound_thread,
        lambda event: deliver(event, post),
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
        _opened, sound.last_target = opened, target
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
        sound.last_target = 0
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
    _sound.use(Nothing(), TARGET_WHILE_CLOSED)
    old, _opened = _opened, None
    if old is not None:
        old.close()
    import sounddevice as sd

    rescan(sd)
    opened, target = _open(sd, mic, headphones)
    with _mapping:
        if _sound.snapshot is not None:
            _sound.snapshot()
    _sound.last_target, _opened = target, opened
    _sound.use(opened.device, target)
    return opened, target


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    with _one_open:
        return _reopen(mic, headphones)
