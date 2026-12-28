import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio import live_input
from ritmelli.audio.device import Device, Nothing
from ritmelli.audio.effects import NO_FILTER
from ritmelli.audio.live_input import LiveInput
from ritmelli.audio.messages import RATE, AudioCommand, Preset, PresetTaken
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
from ritmelli.ports.sound_device import tuning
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


@dataclass
class _Choice:
    command: Preset
    deadline: float
    answered: bool = False


class Sound(BaseSound):
    _openings = count()
    opening = last_target = next(_openings)
    choice: _Choice | None = None
    rendered: Preset | None = None

    def send(self, command: AudioCommand) -> None:
        if isinstance(command, Preset):
            self.choice = _Choice(command, tick_ms() + tuning.PRESET_WAIT_MS)
        super().send(command)

    def _publish(self) -> None:
        if self._mixer.preset is not None:
            self.rendered = self._mixer.preset
        super()._publish()

    def prepare_preset(self, choice: _Choice) -> bool:
        kept, self.rendered = self.rendered, None
        if kept is choice.command and self._mixer.preset is None:
            choice.answered = True
        if choice.answered or self._mixer.preset is not choice.command:
            self._mixer.preset = None
        if not choice.answered and tick_ms() >= choice.deadline:
            choice.answered = True
            token = choice.command.token
            self._mixer.preset = Preset(-token, b"", b"")
            self._outbox.append(PresetTaken(token, NO_FILTER, "none"))
        return self._mixer.preset is not None or kept is choice.command

    def use(self, device: Device, target: int) -> None:
        if not isinstance(device, Nothing):
            self.opening, self.last_target = target and next(self._openings), target
        super().use(device, self.opening)

    def muted(self) -> bool:
        return self._lap.sharing.muted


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


def _ring(sound: Sound, layout: Layout) -> tuple[Ring, Callable[[], None]] | None:
    prepared: _Choice
    ready: bool
    request: tuple[int, int, int, _Choice]

    class FilterRing(Ring):
        def preset(self, data: bytes) -> int:
            nonlocal request
            current = ready and prepared is sound.choice
            first = super().preset(data) if current else NO_FILTER
            request = first, tick_ms(), 1, prepared
            return first

        def preset_state(self) -> tuple[int, int]:
            nonlocal request
            now = tick_ms()
            done, error = super().preset_state()
            first, sent, asks, choice = request
            if first == NO_FILTER or choice is not sound.choice:
                return -first, error
            if choice.answered:
                return done, error
            if done == self._seq[0]:
                choice.answered = True
                return first, error
            if asks < tuning.PRESET_ASKS and now - sent >= tuning.PRESET_AGAIN_MS:
                request = first, now, asks + 1, choice
                super().preset(choice.command.data)
            return -first, error

        def heartbeat(self, mute: bool, at: int | None = None) -> None:
            super().heartbeat(mute or (at is not None and sound.muted()), at)

        def target(self, value: int) -> None:
            nonlocal prepared, ready
            if choice := sound.choice:
                prepared, ready = choice, sound.prepare_preset(choice)
            super().target(sound.last_target if value else 0)

    return open_mapped(
        layout.map, layout.size, lambda memory: FilterRing(memory, layout, tick_ms)
    )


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
        on_event,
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
