import sys
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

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
from ritmelli.ports.shared_memory.run import open_existing, tick_ms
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
from ritmelli.ports.win_volume.run import devices, start_volume


class SoundSetup(NamedTuple):
    mic: str
    headphones: str | None
    ffmpeg: Path
    layout: Path
    m1_log: Path | None
    downbeat: Path | None
    journal: Path | None


LIVE_INPUT = r"Local\RitmelliLiveInput"
_opened: Opened | None = None
_sound: Sound | None = None
_telling_of_a_reader = Lock()


def _open_mapped[T](
    name: str, size: int, build: Callable[[NDArray[np.uint8]], T]
) -> tuple[T, Callable[[], None]] | None:
    mapped = open_existing(name, size)
    if mapped is None:
        return None
    try:
        return build(mapped.memory), mapped.close
    except ValueError:
        mapped.close()
        raise


def open_live() -> tuple[LiveInput, Callable[[], None]] | None:
    return _open_mapped(LIVE_INPUT, live_input.SIZE, LiveInput)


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


def chain_of() -> Callable[[bytes], Chain | str]:
    dll = voice_dll()
    if dll is None:
        print("voice effect: no voz.dll, so only the filter runs it", file=sys.stderr)
        return lambda _preset: "missing"

    def chain(preset: bytes) -> Chain | str:
        made = dll.chain(preset, RATE)
        return f"refused {made}" if isinstance(made, int) else made

    return chain


class _NotingRing(Ring):
    def readers(self) -> tuple[int, ...]:
        global _read_target
        found, target = super().readers(), int(self._target[0])
        if found and target:
            _read_target = target
        return found


def _readers_of_the_open_mic(post: Emit) -> Emit:
    def tell(event: Event) -> None:
        global _reader_news
        if not isinstance(event, FilterReaderBack | FilterReaderLost):
            post(event)
            return
        with _telling_of_a_reader:
            _reader_news = event
            if _opened is not None and _read_target == _last_target:
                post(event)

    return tell


def report_reader_back(post: Emit) -> None:
    with _telling_of_a_reader:
        if isinstance(_reader_news, FilterReaderBack) and _read_target == _last_target:
            post(_reader_news)


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound, _last_target, _read_target, _reader_news
    _read_target = _reader_news = None
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))

    def open_ring() -> tuple[Ring, Callable[[], None]] | None:
        return _open_mapped(
            layout.map, layout.size, lambda memory: _NotingRing(memory, layout, tick_ms)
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
        _last_target, _opened = target, opened
        sound.use(opened.device, target)
        post(DevicesOpenedAtStart(opened.mic, opened.headphones))
        report_filter(post, opened.mic, target)
    loudness = FileLoudness(setup.ffmpeg)
    attach(sound, _readers_of_the_open_mic(post), loudness.measure)
    sound.downbeat = open_downbeat(setup.downbeat)
    sound.start()
    analysis.use(setup.ffmpeg, setup.downbeat)
    stop_volume = start_volume(_active_mic, post)
    stop_watch = watch(devices, lambda listed: post(DeviceListChanged(*listed)))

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


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    global _opened, _last_target
    if _sound is None:
        raise RuntimeError("the sound is not started")
    _sound.use(Nothing(), _last_target)
    old, _opened = _opened, None
    if old is not None:
        old.close()
    import sounddevice as sd

    rescan(sd)
    opened, target = _open(sd, mic, headphones)
    _last_target, _opened = target, opened
    _sound.use(opened.device, target)
    return opened, target
