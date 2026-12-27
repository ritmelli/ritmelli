import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio import live_input
from ritmelli.audio.device import Nothing
from ritmelli.audio.effects import FilterReaderBack, FilterReaderLost
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.messages import RATE
from ritmelli.audio.ring import Chain, Layout, Ring
from ritmelli.audio.run import attach, on_event
from ritmelli.audio.sound import Sound
from ritmelli.audio.tuning import MIC_MAX
from ritmelli.kernel import Emit, Event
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
_opened: Opened | None = None
_sound: Sound | None = None
_read_in: Opened | None = None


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


class _RingOfEachOpening(Ring):
    _opening: Opened | None = None
    _there: Sequence[object] = ()
    _seen: tuple[int, ...] | None = None
    _seen_before: bool | None = None
    _asks: tuple[int, ...] = ()

    def target(self, value: int) -> None:
        super().target(_last_target)
        opening = _opened
        unread = value > 0 and opening is not _read_in
        self._seen_before, self._seen = unread and bool(self._seen), None
        if unread and opening is not self._opening:
            self._opening, self._there = opening, self._slots.tolist()

    def readers(self) -> tuple[int, ...]:
        global _read_in
        if self._seen is None:
            slots = self._slots[self._alive()]
            self._seen = tuple(map(int, slots["dono"]))
            if any(slot not in self._there for slot in slots.tolist()):
                _read_in = self._opening
                self._seen = () if self._seen_before else self._seen
        return self._seen

    def preset(self, data: bytes) -> int:
        self._asks = (self._now_ms(),)
        return super().preset(data)

    def preset_state(self) -> tuple[int, int]:
        done, error = super().preset_state()
        now, asks = self._now_ms(), len(self._asks)
        if done == self._seq[0]:
            return done - 2 * (asks - 1), error
        if asks < PRESET_ASKS and now - self._asks[-1] >= PRESET_AGAIN_MS:
            self._asks = (*self._asks, now)
            super().preset(bytes(self._preset[: self._preset_size[0]]))
        return done, error


def _readers_of_this_opening(post: Emit) -> Emit:
    back_in: Opened | None = None

    def tell(event: Event) -> None:
        nonlocal back_in
        opening = _opened
        if isinstance(event, FilterReaderBack) and opening is _read_in:
            back_in = opening
        of_a_reader = isinstance(event, FilterReaderBack | FilterReaderLost)
        if not of_a_reader or (opening is not None and opening is back_in):
            post(event)

    return tell


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound, _last_target
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))

    def open_ring() -> tuple[Ring, Callable[[], None]] | None:
        return open_mapped(
            layout.map,
            layout.size,
            lambda memory: _RingOfEachOpening(memory, layout, tick_ms),
        )

    sound = _sound = Sound(
        open_ring,
        chain_of(),
        decoder(setup.ffmpeg),
        waveform_decoder(setup.ffmpeg),
        int(WAVE_RATE),
        sound_thread,
        on_event,
        setup.m1_log,
        setup.journal,
        open_live=open_live,
    )
    import sounddevice as sd

    try:
        opened, target = _open(sd, setup.mic, setup.headphones)
    except Exception as error:
        _last_target = 0
        diagnostics.fault(error, "devices_at_start")
        post(DevicesNotOpened(str(error)))
    else:
        _opened, _last_target = opened, target
        sound.use(opened.device, target)
        post(DevicesOpenedAtStart(opened.mic, opened.headphones))
        report_filter(post, opened.mic, target)
    loudness = FileLoudness(setup.ffmpeg)
    attach(sound, _readers_of_this_opening(post), loudness.measure)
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
        global _opened, _sound, _last_target
        stop_watch()
        stop_volume()
        _last_target = 0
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
    global _opened, _last_target
    if _sound is None:
        raise RuntimeError("the sound is not started")
    _sound.use(Nothing(), TARGET_WHILE_CLOSED)
    old, _opened = _opened, None
    if old is not None:
        old.close()
    import sounddevice as sd

    rescan(sd)
    opened, target = _open(sd, mic, headphones)
    _last_target, _opened = target, opened
    _sound.use(opened.device, target)
    return opened, target


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    with _one_open:
        return _reopen(mic, headphones)
