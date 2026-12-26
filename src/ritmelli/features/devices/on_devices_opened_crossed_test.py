from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_opened_names_test import LISTED, answered
from ritmelli.ports.sound_device.effects import OpenDevices

MIC = "devices.choose_mic"
HEADPHONES = "devices.choose_headphones"


@pytest.mark.parametrize(("mic", "before"), [("Usb", "Mic"), ("default", "Usb")])
def test_the_answer_to_the_second_of_two_choices_opens_the_mic_of_the_first(
    mic: str, before: str
) -> None:
    first = replace(LISTED, chosen_mic=mic, list_reopens=1)
    second = OpenDevices(before, None, lane=HEADPHONES)
    after = (mic, "", [OpenDevices(mic, None)])
    assert answered(first, second, (before, None)) == after


@pytest.mark.parametrize(
    ("headphones", "asked", "gives", "again"),
    [
        ("default", ("Usb", "Buds"), "Buds", [OpenDevices("Usb", "default")]),
        ("Phones", ("Usb", "default"), "Phones", []),
    ],
)
def test_the_headphones_of_the_first_of_two_choices_open_unless_they_are_open(
    headphones: str,
    asked: tuple[str, str],
    gives: str,
    again: list[OpenDevices],
) -> None:
    first = replace(LISTED, chosen_headphones=headphones, list_reopens=1)
    second = OpenDevices(*asked, lane=MIC)
    assert answered(first, second, ("Usb", gives)) == ("Usb", headphones, again)


def test_a_device_chosen_before_a_list_has_it_stays_until_a_list_comes() -> None:
    first = replace(LISTED, list_reopens=1)
    choice = OpenDevices("Cam", "Set", lane="devices.choose")
    assert answered(first, choice, ("Cam", "Set")) == ("Cam", "Set", [])
