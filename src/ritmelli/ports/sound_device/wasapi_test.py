import contextlib
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.machine.installed import CAPTURE_KEY, NO_ENHANCEMENTS
from ritmelli.ports.sound_device import wasapi

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

UMC = "IN 1 (BEHRINGER UMC 404HD 192k)"
HEADSET_MIC = "Microphone (USB Headset)"
HEADSET_OUT = "Headphones (USB Headset)"
HEADSET = "USB Headset"
DEVICES = [
    (UMC, 0, 2, 0),
    ("CABLE Output (VB-Audio Virtual Cable)", 1, 2, 0),
    (HEADSET_OUT, 1, 0, 2),
    (HEADSET_MIC, 1, 1, 0),
    (UMC, 1, 4, 0),
    ("CABLE Input (VB-Audio Virtual Cable)", 1, 0, 2),
]
MONITOR = "LG ULTRAWIDE (NVIDIA High Definition Audio)"
EQUAL_NAMES = [*DEVICES, (MONITOR, 1, 0, 2), (MONITOR, 1, 0, 2), (HEADSET_MIC, 1, 1, 0)]
MICS = [
    ("{5D2A-A1}", "IN 2", "BEHRINGER UMC 404HD 192k", True),
    ("{0DIS-AB}", "Microphone", "Headset", False),
    ("{0ACT-CD}", "Microphone", "Headset", True),
    ("{11NE-EF}", "Line", "USB", True),
    ("{CA4E-01}", "Camera", "USB", True),
]
FILTERED = {"{5D2A-A1}", "{0ACT-CD}", "{11NE-EF}"}
NOT_FOUND = "Couldn't find the device \"IN 9\". Check that it's connected."
NO_MIC = "Windows has no microphone that is not a virtual cable."
REFUSED = "Error opening OutputStream: Invalid device"
ENHANCEMENTS_OFF = {
    CAPTURE_KEY + r"\{0ACT-CD}\Properties": 0,
    CAPTURE_KEY + r"\{11NE-EF}\Properties": 1,
}


@dataclass
class Stream:
    settings: dict[str, Any]
    state: str = "made"
    failure: Exception | None = None

    def start(self) -> None:
        if self.failure is not None:
            raise self.failure
        self.state = "open"

    def __enter__(self) -> None:
        self.start()

    def __exit__(self, *_: object) -> None:
        self.state = "closed"
        self.end()

    def end(self) -> None:
        self.settings.get("finished_callback", lambda: None)()


class PortAudioError(Exception):
    pass


@dataclass
class Sd:
    default_input: int
    default_output: int
    devices: list[tuple[str, int, int, int]] = field(default_factory=lambda: DEVICES)
    refused: int = 0
    streams: list[Stream] = field(default_factory=list[Stream])
    WasapiSettings: type = SimpleNamespace
    PortAudioError: type[Exception] = PortAudioError

    def query_hostapis(self) -> list[dict[str, Any]]:
        defaults = {
            "default_input_device": self.default_input,
            "default_output_device": self.default_output,
        }
        return [{"name": "MME"}, {"name": "Windows WASAPI", **defaults}]

    def query_devices(self) -> list[dict[str, Any]]:
        keys = ("name", "hostapi", "max_input_channels", "max_output_channels")
        return [dict(zip(keys, device, strict=True)) for device in self.devices]

    def InputStream(self, **settings: Any) -> Stream:
        self.streams.append(Stream(settings))
        return self.streams[-1]

    def OutputStream(self, **settings: Any) -> Stream:
        if self.refused:
            self.refused -= 1
            raise PortAudioError(REFUSED)
        return self.InputStream(**settings)


ONLY_A_CABLE = Sd(-1, -1, DEVICES[1:2])


def no_com(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    entered: list[str] = []
    monkeypatch.setattr(wasapi, "enter_com", lambda: entered.append("com"))
    return entered


def opening(device: int, channels: int, callback: object) -> dict[str, object]:
    return {
        "device": device,
        "channels": channels,
        "callback": callback,
        "samplerate": 48000,
        "blocksize": 480,
        "dtype": "float32",
        "extra_settings": SimpleNamespace(auto_convert=True),
    }


def test_the_mic_opens_by_its_wasapi_index_with_its_channels_and_auto_convert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, sd = no_com(monkeypatch), Sd(1, 2)
    opened = wasapi.open_devices(sd, "in 1", None, 8)
    [mic] = sd.streams
    assert (entered, opened.mic) == (["com"], UMC)
    assert mic.settings == opening(4, 4, opened.device.from_mic)


def test_default_is_the_windows_default_and_never_a_virtual_cable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_com(monkeypatch)
    pcs = (Sd(1, 2), Sd(4, 5), Sd(8, 7, EQUAL_NAMES))
    opened = [wasapi.open_devices(sd, "default", "default", 8) for sd in pcs]
    found = [(each.mic, each.headphones) for each in opened]
    assert found == [(HEADSET_MIC, HEADSET_OUT), (UMC, None), (HEADSET_MIC, MONITOR)]
    indexes = [[each.settings["device"] for each in sd.streams] for sd in pcs]
    assert indexes == [[3, 2], [4], [3, 7]]


@pytest.mark.parametrize(
    ("sd", "mic", "error"),
    [(Sd(1, 2), "IN 9", NOT_FOUND), (ONLY_A_CABLE, "default", NO_MIC)],
)
def test_a_mic_that_is_not_there_is_refused_before_anything_opens(
    monkeypatch: pytest.MonkeyPatch, sd: Sd, mic: str, error: str
) -> None:
    no_com(monkeypatch)
    with pytest.raises(LookupError) as refused:
        wasapi.open_devices(sd, mic, "default", 8)
    assert (str(refused.value), sd.streams) == (error, [])


def test_headphones_that_do_not_open_close_the_mic_and_a_new_try_opens_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_com(monkeypatch)
    sd = Sd(1, 2, refused=1)
    with pytest.raises(PortAudioError, match="Invalid device"):
        wasapi.open_devices(sd, HEADSET, HEADSET, 8)
    opened = wasapi.open_devices(sd, HEADSET, HEADSET, 8)
    states = [stream.state for stream in sd.streams]
    opened.close()
    assert states == ["closed", "open", "open"]
    assert [stream.state for stream in sd.streams] == ["closed"] * 3
    assert [stream.settings for stream in sd.streams[1:]] == [
        opening(3, 1, opened.device.from_mic),
        opening(2, 2, opened.device.to_headphones) | {"finished_callback": mock.ANY},
    ]


def test_the_target_is_the_hash_of_the_active_mic_with_the_filter_by_its_windows_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def listed(active_only: bool) -> list[tuple[str, str, str]]:
        return [(e, n, d) for e, n, d, active in MICS if active or not active_only]

    def opened(_: object, key: str) -> contextlib.nullcontext[str]:
        return contextlib.nullcontext(key)

    def query(key: str, name: str) -> tuple[int, int]:
        if name != NO_ENHANCEMENTS or key not in ENHANCEMENTS_OFF:
            raise FileNotFoundError(key)
        return ENHANCEMENTS_OFF[key], 4

    names = {"{5d2a-a1}": "IN 2 (2- BEHRINGER UMC 404HD 192k)"}
    monkeypatch.setattr(wasapi, "capture_names", lambda: names)
    monkeypatch.setattr(wasapi, "microphones", listed)
    monkeypatch.setattr(wasapi, "has_filter", FILTERED.__contains__)
    monkeypatch.setattr("winreg.OpenKey", opened)
    monkeypatch.setattr("winreg.QueryValueEx", query)
    wanted = {
        "in 2 (2- behringer umc 404hd 192k)": target_of("{5D2A-A1}"),
        "IN 2 (BEHRINGER UMC 404HD 192k)": 0,
        "Microphone (Headset)": target_of("{0ACT-CD}"),
        "Line (USB)": 0,
        "Camera (USB)": 0,
    }
    assert {name: wasapi.target_of_mic(name) for name in wanted} == wanted
