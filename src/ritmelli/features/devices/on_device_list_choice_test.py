from collections.abc import Callable
from dataclasses import asdict

import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NONE_YET
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)

OPEN = State().put(DevicesState(active_mic="Mic", active_headphones="Phones"))
MOVED = DeviceListChanged(("Mic", "Usb"), ("Speakers", "Buds"), "Mic", "Speakers")
DEFAULTS = OpenDevices("default", "default")


def _asked(choice: Outcome[Result]) -> OpenDevices:
    assert isinstance(choice.reply_on, OpenDevices)
    return choice.reply_on


def _opens(effects: tuple[Effect, ...]) -> list[Effect]:
    return [effect for effect in effects if isinstance(effect, OpenDevices)]


@pytest.mark.parametrize(
    ("choice", "listed", "opened", "again"),
    [
        (ChooseDevices(headphones=""), MOVED, ("Mic", None), []),
        (ChooseDevices(headphones="Phones"), MOVED, ("Mic", "Phones"), [DEFAULTS]),
        (
            ChooseDevices("Usb"),
            MOVED,
            ("Usb", "Phones"),
            [OpenDevices("Usb", "default")],
        ),
        (ChooseDevices("Usb"), NONE_YET, ("Usb", "Phones"), []),
    ],
)
def test_the_first_list_waits_for_a_choice_and_its_answer_opens_only_what_moved_since(
    choice: ChooseDevices,
    listed: DeviceListChanged,
    opened: tuple[str, str | None],
    again: list[OpenDevices],
) -> None:
    chose = choice.apply(OPEN)
    waiting = device_list_changed(chose.state, listed)
    done = devices_opened(waiting.state, DevicesOpened(_asked(chose), *opened))
    after = DevicesState(
        choice.mic or "default",
        "default" if choice.headphones is None else choice.headphones,
        *opened,
        **asdict(listed),
        list_read=True,
        list_reopens=len(again),
    )
    assert waiting.effects == ()
    assert (done.state[DevicesState], _opens(done.effects)) == (after, again)


def _opened(state: State, asked: OpenDevices) -> Outcome[Result]:
    return devices_opened(state, DevicesOpened(asked, "Usb", "Buds"))


def _refused(state: State, asked: OpenDevices) -> Outcome[Result]:
    return devices_failed(state, DevicesFailed(asked, "no device"))


@pytest.mark.parametrize(("answer", "again"), [(_opened, []), (_refused, [DEFAULTS])])
def test_the_first_list_waits_for_the_last_of_two_choices_which_ends_the_wait(
    answer: Callable[[State, OpenDevices], Outcome[Result]], again: list[OpenDevices]
) -> None:
    mic = ChooseDevices("Usb").apply(OPEN)
    headphones = ChooseDevices(headphones="Buds").apply(mic.state)
    first = answer(headphones.state, _asked(mic))
    waiting = device_list_changed(first.state, MOVED)
    last = answer(waiting.state, _asked(headphones))
    assert waiting.effects == ()
    assert waiting.state[DevicesState].choosing == _asked(headphones).lane
    assert _opens(last.effects) == again
    assert last.state[DevicesState].choosing is None
