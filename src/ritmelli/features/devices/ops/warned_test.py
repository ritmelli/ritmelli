from dataclasses import replace

import pytest

from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, State


@pytest.mark.parametrize(
    ("chosen", "opened", "said"),
    [
        (
            ("default", "Phones"),
            ("Mic", "Buds"),
            'Couldn\'t find the headphones "Phones"; using "Buds" until they\'re reconnected.',
        ),
        (
            ("Mic", "Phones"),
            ("Mic", None),
            "Couldn't find the headphones \"Phones\"; using no headphones until they're reconnected.",
        ),
        (
            ("Gone", "Phones"),
            ("Mic", "Buds"),
            'Couldn\'t find the microphone "Gone" or the headphones "Phones"; using "Mic" and "Buds" until they\'re reconnected.',
        ),
        (
            ("Gone", "Phones"),
            ("Mic", None),
            'Couldn\'t find the microphone "Gone" or the headphones "Phones"; using "Mic" and no headphones until they\'re reconnected.',
        ),
    ],
)
def test_the_deck_says_which_chosen_device_is_missing_and_what_opened_instead(
    chosen: tuple[str, str], opened: tuple[str, str | None], said: str
) -> None:
    listed = DevicesState(*chosen, outputs=("Buds",), default_output="Buds")
    error = warned(State().put(listed), *opened)[PlaybackState].error
    assert (None if error is None else error.text) == said


def test_headphones_that_refused_to_open_are_said_until_headphones_open() -> None:
    refused = PlaybackState(error=Message("devices.unopened_headphones", {}, "busy"))
    listed = DevicesState("Gone", outputs=("Phones",), default_output="Phones")
    alone = State().put(replace(listed, active_mic="Mic")).put(refused)
    assert warned(alone, "Mic", None) == alone
    mic_chosen = replace(listed, chosen_mic="Mic", active_headphones="Phones")
    assert warned(alone.put(mic_chosen), "Mic", "Phones")[PlaybackState].error is None
