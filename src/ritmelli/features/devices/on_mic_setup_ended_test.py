import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_checked_test import PLAY_FAILED
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DeviceListChanged,
    DevicesOpened,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)
from ritmelli.testing import run

USB = "Mic (Usb)"
CHOSEN = State().put(DevicesState(USB, "Phones"))


def test_a_mic_setup_that_ended_opens_the_devices_then_checks_every_device() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), None)
    reopen, every = OpenDevices(USB, "Phones"), CheckDevices(only_recorded=False)
    once = DevicesState(USB, "Phones", mic_setup_for=(USB,), silent_checked=True)
    checked = State().put(once)
    first = mic_setup_ended(CHOSEN, ended)
    again = mic_setup_ended(first.state, ended)
    assert (first, again) == (Outcome(checked, effects=(reopen, every)),) * 2


def test_a_mic_setup_that_failed_says_the_mic_is_not_ready_and_opens_nothing() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    another = State().put(DevicesState(mic_setup_for=("Headset",)))
    done = mic_setup_ended(another, ended)
    error = done.state[PlaybackState].error
    assert error is not None and done.effects == ()
    assert done.state[DevicesState].mic_setup_for == ("Headset", USB)
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


def _opened_after(listed: DeviceListChanged) -> State:
    chose = run(DevicesState(), ChooseDevices(headphones="Speakers"))
    assert isinstance(chose.reply_on, OpenDevices)
    opened = DevicesOpened(chose.reply_on, USB, "Speakers")
    return devices_opened(device_list_changed(chose.state, listed).state, opened).state


@pytest.mark.parametrize(
    ("inputs", "outputs", "other"),
    [
        ((), ("Speakers",), None),
        (("Headset", "CABLE Output"), ("Speakers",), PLAY_FAILED),
        (("Headset",), (), None),
    ],
)
def test_a_mic_that_left_while_it_opened_or_was_prepared_is_said_nothing_of(
    inputs: tuple[str, ...], outputs: tuple[str, ...], other: Message | None
) -> None:
    without = DeviceListChanged(inputs, outputs, None, "Speakers")
    left = _opened_after(without)
    for filtered in (False, True):
        assert mic_checked(left, MicChecked(USB, filtered)) == Outcome(left)
    there = _opened_after(DeviceListChanged((USB,), ("Speakers",), USB, "Speakers"))
    preparing = mic_checked(there, MicChecked(USB, False)).state
    gone = device_list_changed(preparing, without).state
    shown = gone if other is None else errored(gone, other)
    failed = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    ended = mic_setup_ended(shown, failed)
    assert (ended.effects, ended.state[PlaybackState].error) == ((), other)
    assert ended.state[DevicesState].mic_setup_for == (USB,)


def test_a_mic_that_the_list_may_still_have_is_prepared() -> None:
    lists = (
        DeviceListChanged(("Headset", USB), ("Speakers",), "Headset", "Speakers"),
        DeviceListChanged(("",), ("Speakers",), "", "Speakers"),
        DeviceListChanged((), (), None, None),
    )
    checks = [
        mic_checked(_opened_after(each), MicChecked(USB, False)) for each in lists
    ]
    assert [each.effects for each in checks] == [(RunMicSetup(USB),)] * 3
