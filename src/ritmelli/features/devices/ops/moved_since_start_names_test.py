from dataclasses import replace

import pytest

from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices


@pytest.mark.parametrize(
    ("opened", "defaults", "moved"),
    [
        (("Mic", "Phones"), ("Mic", "PHONES"), True),
        (("Mic", None), ("Mic", ""), True),
        (("Mic", ""), ("Mic", None), True),
        (("Mic", "Phones"), ("", "Phones"), True),
        (("", ""), ("", ""), False),
    ],
)
def test_a_windows_default_is_compared_as_it_comes_with_no_name_apart_from_none(
    opened: tuple[str, str | None], defaults: tuple[str, str | None], moved: bool
) -> None:
    active = DevicesState("default", "default", *opened, inputs=("Mic", ""))
    default_input, default_output = defaults
    now = replace(active, default_input=default_input, default_output=default_output)
    follows = OpenDevices("default", "default")
    assert moved_since_start(State().put(now), follows) is moved
