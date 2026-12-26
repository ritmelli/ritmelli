from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices

LISTED = DevicesState(
    "Mic",
    "Buds",
    inputs=("Mic", "Usb"),
    outputs=("Buds", "Phones"),
    default_input="Mic",
    default_output="Phones",
    list_read=True,
)
RENAMED = replace(LISTED, outputs=("BUDS", "Phones"), default_input="Usb")
NO_NAME = replace(
    LISTED,
    inputs=("", "Usb"),
    outputs=("", "Buds"),
    default_input="",
    default_output="",
)


def answered(
    devices: DevicesState, asked: OpenDevices, gives: tuple[str, str | None], /
) -> tuple[str, str, list[OpenDevices]]:
    choosing = State().put(replace(devices, choosing=asked.lane))
    done = devices_opened(choosing, DevicesOpened(asked, *gives))
    after = done.state[DevicesState]
    again = [each for each in done.effects if isinstance(each, OpenDevices)]
    return after.chosen_mic, after.chosen_headphones, again


@pytest.mark.parametrize(
    ("listed", "asked", "gives", "chosen", "again"),
    [
        (LISTED, ("us", "bud"), ("Usb", "Buds"), ("Usb", "Buds"), []),
        (
            LISTED,
            ("us", "default"),
            ("Usb", "Buds"),
            ("Usb", "default"),
            [OpenDevices("Usb", "default")],
        ),
        (
            RENAMED,
            ("default", "Buds"),
            ("Mic", "BUDS"),
            ("default", "Buds"),
            [OpenDevices("default", "Buds")],
        ),
        (LISTED, ("Usb", "Phones"), ("Usb 2", "Phones 2"), ("Usb", "Phones"), []),
        (NO_NAME, ("default", "default"), ("", ""), ("default", "default"), []),
        (NO_NAME, ("Usb", None), ("Usb", None), ("Usb", ""), []),
    ],
)
def test_a_device_that_opened_by_another_spelling_stays_when_a_list_in_the_middle_has_it(
    listed: DevicesState,
    asked: tuple[str, str | None],
    gives: tuple[str, str | None],
    chosen: tuple[str, str],
    again: list[OpenDevices],
) -> None:
    choice = OpenDevices(*asked, lane="devices.choose")
    assert answered(listed, choice, gives) == (*chosen, again)
