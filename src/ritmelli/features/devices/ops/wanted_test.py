import pytest

from ritmelli.features.devices.ops.wanted import wanted, wanted_after_choice
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices


def test_a_list_read_with_none_of_a_kind_opens_the_windows_default_for_it() -> None:
    no_mic = State().put(DevicesState("Mic", "", outputs=("Phones",)))
    no_phones = State().put(DevicesState("Mic", "Phones", inputs=("Mic",)))
    assert (wanted(no_mic).mic, wanted(no_phones).headphones) == ("default", "default")


def test_a_chosen_device_listed_in_another_case_is_still_the_one_asked() -> None:
    listed = DevicesState("Usb", "Buds", inputs=("USB",), outputs=("BUDS",))
    assert wanted(State().put(listed)) == OpenDevices("Usb", "Buds")


@pytest.mark.parametrize(
    ("said", "opened", "asked"),
    [
        (("us", ""), ("Usb Pro", "Buds Pro"), ("Usb Pro", None)),
        (("Usb", "Buds"), ("Usb Pro", "Buds Pro"), ("Usb", "Buds")),
        (
            ("default", "default"),
            ("Default Mic", "Default Out"),
            ("default", "default"),
        ),
        (("Gone", "bud"), ("Usb", "Buds Gone"), ("default", "default")),
    ],
)
def test_after_a_choice_only_a_listed_device_that_opened_by_a_part_of_a_name_is_kept(
    said: tuple[str, str], opened: tuple[str, str], asked: tuple[str, str | None]
) -> None:
    inputs = ("Usb", "Usb Pro", "Default Mic")
    outputs = ("Buds", "Buds Pro", "Default Out")
    devices = DevicesState(*said, *opened, inputs=inputs, outputs=outputs)
    assert wanted_after_choice(State().put(devices)) == OpenDevices(*asked)
