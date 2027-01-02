import sys
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio import live_input
from ritmelli.audio.device import Device, NoMicrophone, Nothing
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.messages import RATE, AudioEvent, MicRate, ReadersChanged
from ritmelli.audio.ring import Chain, Layout
from ritmelli.audio.run import attach, on_event
from ritmelli.audio.sound import Sound
from ritmelli.audio.tuning import MIC_MAX
from ritmelli.kernel import Emit
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.ffmpeg.run import FileLoudness, decoder, waveform_decoder
from ritmelli.ports.ffmpeg.tuning import WAVE_RATE
from ritmelli.ports.onnx.downbeat import open_downbeat
from ritmelli.ports.realtime.run import above_normal, sound_thread
from ritmelli.ports.shared_memory.filter_ring import effect_unanswered, opened_ring
from ritmelli.ports.shared_memory.run import open_mapped
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesNotOpened,
    DevicesOpenedAtStart,
    MicChecked,
)
from ritmelli.ports.sound_device.rescan import rescan
from ritmelli.ports.sound_device.tuning import ANSWER_S, LET_GO_S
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


class FilterInUse:
    """The filter keeps its target while no device is open, so the game keeps the music,
    the mute and the voice effect. The features hear of no reader until a mic opens:
    a reader seen before that would end their tries to open it. On the same target they
    then hear the rate again if the last voice effect has no answer, which makes them
    send it again: the filter that had to answer it may have closed first. One with an
    answer stays as it is: sent again, the raw voice would join the one with the effect
    that still waits in the ring."""

    def __init__(
        self, tell: Callable[[AudioEvent], None], unanswered: Callable[[], bool]
    ) -> None:
        self.target = 0
        self._tell = tell
        self._unanswered = unanswered
        self._readers = 0
        self._rate: MicRate | None = None
        self._closed = False
        self._telling = threading.Lock()

    def told(self, event: AudioEvent) -> None:
        with self._telling:
            if isinstance(event, MicRate):
                self._rate = event
            if isinstance(event, ReadersChanged):
                self._readers = event.count
                if self._closed:
                    return
            self._tell(event)

    def close(self, sound: Sound) -> None:
        with self._telling:
            self._closed = True
            self._tell(ReadersChanged(0))
        sound.use(Nothing(), self.target)

    def open(self, sound: Sound, device: Device, target: int) -> None:
        same = target == self.target
        if self._readers and target != self.target:
            sound.use(device, 0)
            time.sleep(LET_GO_S)
        self.target = target
        sound.use(device, target)
        alone = isinstance(device, NoMicrophone)
        lost = same and not alone and self._answer_lost()
        with self._telling:
            self._closed = alone
            if lost and self._rate is not None:
                self._tell(self._rate)
            self._tell(ReadersChanged(0 if self._closed else self._readers))

    def _answer_lost(self) -> bool:
        if not self._unanswered():
            return False
        time.sleep(ANSWER_S)
        return self._unanswered()


LIVE_INPUT = r"Local\RitmelliLiveInput"
one_mic_setup = threading.Lock()
_one_open = threading.Lock()
_opened: Opened | None = None
_sound: tuple[Sound, FilterInUse] | None = None


def open_live() -> tuple[LiveInput, Callable[[], None]] | None:
    return open_mapped(LIVE_INPUT, live_input.SIZE, LiveInput)


def _active_mic() -> str | None:
    return None if _opened is None else _opened.mic


def _open(sd: Any, mic: str, headphones: str | None, kept: int) -> tuple[Opened, int]:
    opened = open_devices(sd, mic, headphones, int(MIC_MAX))
    if opened.mic is None:
        return opened, kept
    try:
        return opened, target_of_mic(opened.mic)
    except Exception:
        opened.close()
        raise


def report_filter(post: Emit, mic: str | None, target: int) -> None:
    if mic is None:
        return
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


def start(post: Emit, setup: SoundSetup) -> Callable[[], None]:
    global _opened, _sound
    above_normal()
    layout = Layout.parse(setup.layout.read_text("utf-8"))
    in_use = FilterInUse(on_event, partial(effect_unanswered, layout))
    sound = Sound(
        lambda: opened_ring(layout),
        chain_of(),
        decoder(setup.ffmpeg),
        waveform_decoder(setup.ffmpeg),
        int(WAVE_RATE),
        sound_thread,
        in_use.told,
        setup.m1_log,
        setup.journal,
        open_live=open_live,
    )
    _sound = sound, in_use
    import sounddevice as sd

    try:
        opened, target = _open(sd, setup.mic, setup.headphones, in_use.target)
    except Exception as error:
        diagnostics.fault(error, "devices_at_start")
        post(DevicesNotOpened(str(error)))
    else:
        _opened, in_use.target = opened, target
        sound.use(opened.port, target)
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
    sound, in_use = _sound
    in_use.close(sound)
    old, _opened = _opened, None
    if old is not None:
        old.close()
    import sounddevice as sd

    rescan(sd)
    opened, target = _open(sd, mic, headphones, in_use.target)
    _opened = opened
    in_use.open(sound, opened.port, target)
    return opened, target


def reopen(mic: str, headphones: str | None) -> tuple[Opened, int]:
    with _one_open:
        return _reopen(mic, headphones)
