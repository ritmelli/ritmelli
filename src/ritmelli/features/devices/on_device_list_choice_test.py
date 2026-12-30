from collections.abc import Callable
from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NONE_YET
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.storage.effects import SaveSettings

MOVED = DeviceListChanged(("Mic", "Usb"), ("Speakers", "Buds"), "Mic", "Speakers")
DEFAULTS = OpenDevices("default", "default")
MIC = OpenDevices("Usb", "default", lane="devices.choose_mic")
HEADPHONES = OpenDevices("default", "Buds", lane="devices.choose_headphones")


def _choosing(asked: OpenDevices) -> State:
    devices = DevicesState(active_mic="Mic", active_headphones="Phones")
    return State().put(replace(devices, choosing=asked.lane))


def _opens(effects: tuple[Effect, ...]) -> list[Effect]:
    return [effect for effect in effects if isinstance(effect, OpenDevices)]


@pytest.mark.parametrize(
    ("asked", "listed", "opened", "again"),
    [
        (
            replace(HEADPHONES, headphones=None),
            MOVED,
            ("Mic", None),
            [OpenDevices("default", None)],
        ),
        (
            replace(HEADPHONES, headphones="Phones"),
            MOVED,
            ("Mic", "Phones"),
            [DEFAULTS],
        ),
        (
            OpenDevices("Gone", None, lane="devices.choose"),
            MOVED,
            ("Gone", None),
            [OpenDevices("default", None)],
        ),
        (MIC, NONE_YET, ("Usb", "Phones"), []),
    ],
)
def test_a_list_waits_for_a_choice_and_its_answer_opens_only_what_moved_since(
    asked: OpenDevices,
    listed: DeviceListChanged,
    opened: tuple[str, str | None],
    again: list[OpenDevices],
) -> None:
    empty = device_list_changed(_choosing(asked), NONE_YET)
    waiting = device_list_changed(empty.state, listed)
    done = devices_opened(waiting.state, DevicesOpened(asked, *opened))
    after = DevicesState(
        asked.mic,
        asked.headphones or "",
        *opened,
        **asdict(listed),
        list_read=True,
        list_reopens=len(again),
        mics_waiting=(OPENING,) * len(again),
    )
    saved = (
        SaveSettings("devices.chosen_mic", asked.mic),
        SaveSettings("devices.chosen_headphones", asked.headphones or ""),
    )
    assert waiting.effects == ()
    assert (done.state[DevicesState], done.effects) == (after, (*saved, *again))


def _opened(state: State, asked: OpenDevices) -> Outcome[Result]:
    return devices_opened(state, DevicesOpened(asked, "Usb", "Buds"))


def _refused(state: State, asked: OpenDevices) -> Outcome[Result]:
    return devices_failed(state, DevicesFailed(asked, "no device"))


@pytest.mark.parametrize(("answer", "again"), [(_opened, []), (_refused, [DEFAULTS])])
def test_the_first_list_waits_for_the_last_of_two_choices_which_ends_the_wait(
    answer: Callable[[State, OpenDevices], Outcome[Result]], again: list[OpenDevices]
) -> None:
    first = answer(_choosing(HEADPHONES), MIC)
    waiting = device_list_changed(first.state, MOVED)
    last = answer(waiting.state, HEADPHONES)
    assert waiting.effects == ()
    assert waiting.state[DevicesState].choosing == HEADPHONES.lane
    assert _opens(last.effects) == again
    assert last.state[DevicesState].choosing is None
