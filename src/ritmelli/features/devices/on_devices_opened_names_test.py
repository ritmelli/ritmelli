from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Effect, State
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings

MIC = "devices.choose_mic"
HEADPHONES = "devices.choose_headphones"
BOTH = "devices.choose"
LISTED = DevicesState(
    "Mic",
    "Buds",
    inputs=("Mic", "Usb"),
    outputs=("Buds", "Phones"),
    default_input="Mic",
    default_output="Phones",
    list_read=True,
)
FOLLOWS = replace(LISTED, chosen_headphones="default")
SAME_LIST = replace(LISTED, list_reopens=1)
PRO = replace(LISTED, inputs=("Mic", "Usb Pro"), outputs=("Buds Pro", "Phones"))
RENAMED = replace(LISTED, inputs=("Mic", "USB"), outputs=("BUDS", "Phones"))
NO_NAME = replace(FOLLOWS, chosen_mic="default", default_input="", default_output="")
Names = tuple[str, str | None]


def answered(
    devices: DevicesState, lane: str, asked: Names, gives: Names, /
) -> tuple[Effect, ...]:
    choosing = State().put(replace(devices, choosing=lane))
    opened = DevicesOpened(OpenDevices(*asked, lane=lane), *gives)
    done = devices_opened(choosing, opened)
    after = done.state[DevicesState]
    assert done.effects[:2] == answer(after.chosen_mic, after.chosen_headphones)
    return done.effects


def answer(mic: str, headphones: str, again: Names | None = None) -> tuple[Effect, ...]:
    said = {"devices.chosen_mic": mic, "devices.chosen_headphones": headphones}
    saved = tuple(SaveSettings(key, name) for key, name in said.items())
    return saved if again is None else (*saved, OpenDevices(*again))


@pytest.mark.parametrize(
    ("listed", "lane", "said", "gives", "again"),
    [
        (FOLLOWS, MIC, ("us", "default"), ("Usb", "Buds"), ("Usb", "default")),
        (SAME_LIST, BOTH, ("Usb", "Phones"), ("Usb 2", "Phones 2"), None),
        (LISTED, MIC, ("Usb", "Buds"), ("Usb", "Buds Pro"), ("Usb", "Buds")),
        (PRO, MIC, ("Usb", "Buds"), ("Usb Pro", "Buds Pro"), ("Usb Pro", "default")),
        (RENAMED, BOTH, ("Usb", "Buds"), ("USB", "BUDS"), None),
        (NO_NAME, BOTH, ("default", "default"), ("", ""), None),
    ],
)
def test_a_choice_saves_what_was_said_and_opens_again_only_what_is_not_open(
    listed: DevicesState,
    lane: str,
    said: tuple[str, str],
    gives: Names,
    again: Names | None,
) -> None:
    assert answered(listed, lane, said, gives) == answer(*said, again)
