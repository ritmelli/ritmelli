from dataclasses import replace

import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.ops.track_open import CHECKING, track_open
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run

GONE = DevicesState("Gone", "Phones", inputs=("Mic", "Usb"), outputs=("Buds",))
OPEN = replace(GONE, active_mic="Mic", active_headphones="Buds")
LOST = replace(GONE, reader_lost=True, reader_reopens=1)


def _missing(done: Outcome[Result]) -> str | None:
    error = done.state[PlaybackState].error
    return None if error is None else error.key


@pytest.mark.parametrize(
    ("lane", "after"),
    [
        (None, replace(OPEN, mics_waiting=(CHECKING,))),
        (
            "devices.reader_reopen",
            replace(LOST, active_mic="Mic", active_headphones="Buds"),
        ),
    ],
)
def test_a_reopen_says_what_is_missing_and_ends_a_lost_reader_count_unless_its_rule_asked(
    lane: str | None, after: DevicesState
) -> None:
    opened = DevicesOpened(OpenDevices("default", "default", lane=lane), "Mic", "Buds")
    before = track_open(LOST) if lane is None else LOST
    done = devices_opened(State().put(before), opened)
    seen = (done.state[DevicesState], done.effects, _missing(done))
    assert seen == (after, (), "devices.missing_both")


def test_a_choice_that_names_no_device_opens_nothing() -> None:
    assert run(GONE, ChooseDevices()) == Outcome(State().put(GONE))


@pytest.mark.parametrize(
    ("sent", "mic", "headphones", "missing"),
    [
        (ChooseDevices("default"), "default", "Phones", "devices.missing_headphones"),
        (ChooseDevices(headphones="default"), "Gone", "default", "devices.missing_mic"),
        (ChooseDevices("Mic", ""), "Mic", "", None),
    ],
)
def test_a_choice_that_opens_saves_those_named_and_says_one_left_out_is_missing(
    sent: ChooseDevices, mic: str, headphones: str, missing: str | None
) -> None:
    chose = run(GONE, sent)
    asked = chose.reply_on
    assert isinstance(asked, OpenDevices)
    assert chose.state[DevicesState].choosing == asked.lane
    given = asked.headphones and "Buds"
    active = replace(OPEN, active_headphones=given)
    after = replace(active, chosen_mic=mic, chosen_headphones=headphones)
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    opened = devices_opened(chose.state, DevicesOpened(asked, "Mic", given))
    seen = (opened.state[DevicesState], opened.effects, _missing(opened))
    assert seen == (after, saved, missing)
