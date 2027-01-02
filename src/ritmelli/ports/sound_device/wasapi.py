import contextlib
from collections import deque
from collections.abc import Callable
from functools import partial
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.device import Device, NoMicrophone
from ritmelli.audio.messages import BLOCK, CHANNELS, RATE
from ritmelli.audio.ring import target_of
from ritmelli.machine.installed import CAPTURE_KEY, NO_ENHANCEMENTS
from ritmelli.machine.mic_slots import has_filter, microphones
from ritmelli.ports.sound_device.effects import NO_MICROPHONE
from ritmelli.ports.sound_device.headphones import Headphones
from ritmelli.ports.win_volume.com import enter_com
from ritmelli.ports.win_volume.run import capture_names

CABLE = "cable"

Listed = list[tuple[int, Any]]


class NoDevice(LookupError):
    expected = True


class Wasapi:
    def __init__(self, voice_blocks: int) -> None:
        self._queued = np.zeros((voice_blocks, BLOCK, CHANNELS), np.float32)
        self._written = 0
        self._played = 0
        self._voice: deque[NDArray[np.float32]] = deque(maxlen=voice_blocks)

    def headphones(self, block: NDArray[np.float32]) -> None:
        if self._written - self._played < len(self._queued):
            np.copyto(self._queued[self._written % len(self._queued)], block)
            self._written += 1

    def forget_queued(self) -> None:
        self._played = self._written

    def voice(self) -> NDArray[np.float32] | None:
        return self._voice.popleft() if self._voice else None

    def from_mic(self, indata: NDArray[np.float32], *_: object) -> None:
        self._voice.append(indata.mean(axis=1))

    def to_headphones(self, outdata: NDArray[np.float32], *_: object) -> None:
        if self._played < self._written:
            outdata[:] = self._queued[self._played % len(self._queued)]
            self._played += 1
        else:
            outdata.fill(0)


class Opened(NamedTuple):
    device: Wasapi
    mic: str | None
    close: Callable[[], None]
    output: Headphones | None

    @property
    def headphones(self) -> str | None:
        return None if self.output is None else self.output.name

    @property
    def port(self) -> Device:
        return NoMicrophone(self.device) if self.mic is None else self.device


def _chosen(
    asked: str | None, listed: Listed, api: Any, kind: str
) -> tuple[int, Any] | None:
    if asked != "default":
        return None if asked is None else _find(listed, asked, kind)
    index = api[f"default_{kind}_device"]
    found = [(at, d) for at, d in listed if at == index]
    if kind == "input":
        found += [(at, d) for at, d in listed if d["max_input_channels"] > 0]
    return next((each for each in found if CABLE not in each[1]["name"].lower()), None)


def _find(listed: Listed, name: str, kind: str) -> tuple[int, Any]:
    asked, channels = name.lower(), f"max_{kind}_channels"
    whole_name_first = sorted(listed, key=lambda each: each[1]["name"].lower() != asked)
    for index, device in whole_name_first:
        if asked in device["name"].lower() and device[channels] > 0:
            return index, device
    raise NoDevice(f"Couldn't find the device \"{name}\". Check that it's connected.")


def open_devices(
    sd: Any, mic: str, headphones: str | None, voice_blocks: int
) -> Opened:
    enter_com()
    apis = sd.query_hostapis()
    api = next(i for i, each in enumerate(apis) if "WASAPI" in each["name"])
    listed = [(i, d) for i, d in enumerate(sd.query_devices()) if d["hostapi"] == api]
    chosen_mic = _chosen(mic, listed, apis[api], "input")
    out = _chosen(headphones, listed, apis[api], "output")
    if chosen_mic is None and out is None:
        raise NoDevice(NO_MICROPHONE)
    device = Wasapi(voice_blocks)
    shared = {"samplerate": RATE, "blocksize": BLOCK, "dtype": "float32"}
    shared["extra_settings"] = sd.WasapiSettings(auto_convert=True)
    opened_mic = output = None
    with contextlib.ExitStack() as streams:
        if chosen_mic is not None:
            mic_at, mic_device = _find(listed, chosen_mic[1]["name"], "input")
            opened_mic = mic_device["name"]
            streams.enter_context(
                sd.InputStream(
                    device=mic_at,
                    channels=mic_device["max_input_channels"],
                    callback=device.from_mic,
                    **shared,
                )
            )
        if out is not None:
            made = partial(
                sd.OutputStream,
                device=out[0],
                channels=CHANNELS,
                callback=device.to_headphones,
                **shared,
            )
            output = Headphones(out[1]["name"], made, device.forget_queued)
            streams.callback(output.close)
        return Opened(device, opened_mic, streams.pop_all().close, output)


def _enhanced(endpoint: str) -> bool:
    import winreg

    path = rf"{CAPTURE_KEY}\{endpoint}\Properties"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as props:
            return not winreg.QueryValueEx(props, NO_ENHANCEMENTS)[0]
    except OSError:
        return True


def target_of_mic(name: str) -> int:
    windows = capture_names()
    for endpoint, registered, device in microphones(active_only=True):
        shown = windows.get(endpoint.lower()) or f"{registered} ({device})"
        if shown.lower() == name.lower():
            ready = has_filter(endpoint) and _enhanced(endpoint)
            return target_of(endpoint) if ready else 0
    return 0
