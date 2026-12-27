import pytest

from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State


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
