from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_test import GONE
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices


@pytest.mark.parametrize("lane", ["devices.retry", None])
def test_a_reopen_asked_before_a_choice_opens_the_chosen_and_says_nothing(
    lane: str | None,
) -> None:
    before = OpenDevices("default", "default", lane=lane)
    chosen = replace(GONE, chosen_mic="Usb", chosen_headphones="Buds")
    done = devices_opened(State().put(chosen), DevicesOpened(before, "Mic", "Buds"))
    opened = replace(chosen, active_mic="Mic", active_headphones="Buds")
    assert done == Outcome(State().put(opened), effects=(OpenDevices("Usb", "Buds"),))
