import pytest

from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import MicChecked


@pytest.mark.parametrize(
    ("chosen", "opened", "said"),
    [
        (("USB", "BUDS"), ("Usb", "Buds"), None),
        (
            ("default", "Default"),
            ("Mic", "Buds"),
            'Couldn\'t find the headphones "Default"; using "Buds" until they\'re reconnected.',
        ),
        (
            ("Mic", "Phones"),
            ("Mic", None),
            "Couldn't find the headphones \"Phones\"; using no headphones until they're reconnected.",
        ),
        (
            ("Default", "Phones"),
            ("Mic", "Buds"),
            'Couldn\'t find the microphone "Default" or the headphones "Phones"; using "Mic" and "Buds" until they\'re reconnected.',
        ),
        (
            ("Gone", "Phones"),
            ("Mic", None),
            'Couldn\'t find the microphone "Gone" or the headphones "Phones"; using "Mic" and no headphones until they\'re reconnected.',
        ),
    ],
)
def test_the_deck_says_which_chosen_device_is_missing_and_what_opened_instead(
    chosen: tuple[str, str], opened: tuple[str, str | None], said: str | None
) -> None:
    error = warned(State().put(DevicesState(*chosen)), *opened)[PlaybackState].error
    assert (None if error is None else error.text) == said


def test_the_setup_of_the_open_mic_is_said_until_it_ends() -> None:
    gone = DevicesState("Gone", mic_setup_for=("Mic",))
    preparing = mic_checked(State().put(gone), MicChecked("Usb", False)).state
    covered = preparing.put(PlaybackState())
    assert warned(covered, "Usb", None) != covered
    for refused in (False, True):
        assert warned(preparing, "Usb", None, refused=refused) == preparing
        error = warned(preparing, "Mic", None, refused=refused)[PlaybackState].error
        assert error is not None
        assert (error.key == "devices.unopened_headphones") == refused
