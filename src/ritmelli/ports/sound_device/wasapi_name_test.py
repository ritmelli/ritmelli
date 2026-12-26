import pytest

from ritmelli.ports.sound_device import wasapi
from ritmelli.ports.sound_device.wasapi_test import Sd, no_com

MIC = "Microphone (Realtek(R) Audio)"
HEADPHONES = "Headphones (Realtek(R) Audio)"
LONG_NAMES_FIRST = [
    (f"Headset {MIC}", 1, 2, 0),
    (MIC, 1, 2, 0),
    (f"Speakers / {HEADPHONES}", 1, 0, 2),
    (HEADPHONES, 1, 0, 2),
]


def test_the_device_with_the_whole_name_opens_and_not_one_whose_name_holds_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_com(monkeypatch)
    sd = Sd(1, 3, LONG_NAMES_FIRST)
    wasapi.open_devices(sd, "default", "default", 8)
    wasapi.open_devices(sd, MIC.lower(), HEADPHONES.lower(), 8)
    assert [stream.settings["device"] for stream in sd.streams] == [1, 3] * 2
