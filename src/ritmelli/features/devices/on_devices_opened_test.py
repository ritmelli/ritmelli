from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NONE_YET
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run

GONE = DevicesState("Gone", "Phones", inputs=("Mic", "Usb"), outputs=("Buds",))
OPEN = replace(GONE, active_mic="Mic", active_headphones="Buds")
LOST = replace(GONE, reader_lost=True, reader_reopens=1)
LATER = DeviceListChanged(("Mic", "Usb"), ("Buds", "Phones"), "Mic", "Phones")


def _missing(done: Outcome[Result]) -> str | None:
    error = done.state[PlaybackState].error
    return None if error is None else error.key


@pytest.mark.parametrize(
    ("lane", "after"),
    [
        (None, OPEN),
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
    done = devices_opened(State().put(LOST), opened)
    seen = (done.state[DevicesState], done.effects, _missing(done))
    assert seen == (after, (), "devices.missing_both")


def test_a_choice_that_names_no_device_opens_nothing() -> None:
    assert run(GONE, ChooseDevices()) == Outcome(State().put(GONE))


@pytest.mark.parametrize(
    ("sent", "gives", "missing", "again"),
    [
        (
            ChooseDevices("default"),
            ("Mic", "Buds"),
            "devices.missing_headphones",
            (OpenDevices("default", "Phones"),),
        ),
        (
            ChooseDevices(headphones="default"),
            ("Mic", "Buds"),
            "devices.missing_mic",
            (OpenDevices("default", "default"),),
        ),
        (ChooseDevices("Mic", ""), ("Mic", None), None, ()),
    ],
)
def test_a_choice_is_saved_then_one_left_out_that_is_back_or_a_default_that_moved_opens(
    sent: ChooseDevices,
    gives: tuple[str, str | None],
    missing: str | None,
    again: tuple[OpenDevices, ...],
) -> None:
    chose = run(replace(GONE, list_read=True), sent)
    assert isinstance(chose.reply_on, OpenDevices)
    answer = DevicesOpened(chose.reply_on, *gives)
    mic = GONE.chosen_mic if sent.mic is None else sent.mic
    headphones = "Phones" if sent.headphones is None else sent.headphones
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    for no_later in (chose, device_list_changed(chose.state, NONE_YET)):
        kept = devices_opened(no_later.state, answer)
        assert (kept.effects, kept.state[DevicesState].list_reopens) == (saved, 0)
    later = device_list_changed(chose.state, LATER)
    opened = devices_opened(later.state, answer)
    active = DevicesState(mic, headphones, *gives, **asdict(LATER), list_read=True)
    after = replace(active, list_reopens=len(again))
    seen = (opened.state[DevicesState], opened.effects, _missing(opened))
    assert (later.effects, seen) == ((), (after, saved + again, missing))
