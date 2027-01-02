from runpy import run_path

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.sound_device import run, start
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesChecked,
    DevicesFailed,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)
from ritmelli.ports.sound_device.mock import check_devices, open_devices, run_mic_setup


def opened(*asked: OpenDevices) -> list[Event]:
    events: list[Event] = []
    for each in asked:
        open_devices(each, events.append)
    return events


def test_the_mock_opens_the_names_asked_and_default_as_a_mock_device() -> None:
    named, default = OpenDevices("IN 1", None), OpenDevices("default", "default")
    assert opened(named, default) == [
        DevicesOpened(of=named, mic="IN 1", headphones=None),
        DevicesOpened(of=default, mic="Mock device", headphones="Mock device"),
    ]


def test_a_name_that_ends_in_broken_fails_for_either_device() -> None:
    mic, out = OpenDevices("IN 1:broken", None), OpenDevices("IN 1", "Out:broken")
    assert opened(mic, out) == [
        DevicesFailed(of=mic, reason="mock device broken"),
        DevicesFailed(of=out, reason="mock device broken"),
    ]


def test_the_mock_mic_setup_ends_with_no_error() -> None:
    asked, told = RunMicSetup("IN 1"), list[Event]()
    run_mic_setup(asked, told.append)
    assert told == [MicSetupEnded(asked, None)]


def test_the_mock_check_finds_no_silent_device() -> None:
    asked, told = CheckDevices(only_recorded=False), list[Event]()
    check_devices(asked, told.append)
    assert told == [DevicesChecked(asked, ())]


def test_the_real_executor_raises_until_the_sound_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    just_loaded = run_path(start.__file__)
    monkeypatch.setattr(run, "started", just_loaded["started"])
    with pytest.raises(RuntimeError) as error:
        run.open_devices(OpenDevices("default", "default"), print)
    assert str(error.value) == "the sound is not started"
