from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_choice_test import DEFAULTS
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_at_start import (
    devices_opened_at_start,
)
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.track_open import OPENING, track_open
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Rejected, Result, State
from ritmelli.ports.sound_device.effects import (
    NO_MICROPHONE,
    DeviceListChanged,
    DevicesOpened,
    DevicesOpenedAtStart,
    OpenDevices,
)
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run

CABLE = "CABLE Output"
NO_MIC = ("devices.missing_mic_none", dict[str, object]())
ALONE = DevicesState(
    active_headphones="Phones",
    outputs=("Phones", "Speakers"),
    default_output="Phones",
    list_read=True,
)
RETRY = replace(DEFAULTS, lane="devices.retry")


def _alone(state: State, asked: OpenDevices) -> Outcome[Result]:
    return devices_opened(state, DevicesOpened(asked, None, "Phones"))


def _chose(devices: DevicesState, sent: ChooseDevices) -> Outcome[Result]:
    asked = run(devices, sent)
    assert isinstance(asked.reply_on, OpenDevices)
    return _alone(asked.state, asked.reply_on)


def test_with_no_microphone_a_choice_of_headphones_opens_them_and_is_saved() -> None:
    for before in replace(ALONE, active_mic="Mic"), replace(ALONE, inputs=(CABLE,)):
        done = _chose(before, ChooseDevices(headphones="Phones"))
        assert done.rejected is None and done.effects == (
            SaveSettings("devices.chosen_mic", "default"),
            SaveSettings("devices.chosen_headphones", "Phones"),
        )
        assert done.state[DevicesState].active_mic is None
        assert w.said(done.state) == NO_MIC
        assert waited(done.state, ENDED) == Outcome(done.state)


def test_a_listed_microphone_that_did_not_open_is_tried_again_with_the_music_on() -> (
    None
):
    for inputs in (("Mic",), (CABLE, "")):
        listed = replace(ALONE, inputs=inputs, list_reopens=1)
        state, asked = State().put(track_open(listed)), DEFAULTS
        for _ in range(1, int(LIST_TRIES)):
            done = _alone(state, asked)
            again = waited(done.state, ENDED)
            assert (done.effects, again.effects) == ((ENDED.of,), (RETRY,))
            assert w.said(done.state) == NO_MIC
            state, asked = again.state, RETRY
        last = _alone(state, asked)
        assert last.effects == () and not last.state[DevicesState].mics_waiting
    chose = _chose(replace(ALONE, inputs=("Mic",)), ChooseDevices(headphones="Phones"))
    assert chose.effects[2:] == (ENDED.of,)


def test_the_default_microphone_chosen_with_none_gives_the_one_in_use_back() -> None:
    cable = replace(ALONE, chosen_mic=CABLE, active_mic=CABLE, inputs=(CABLE,))
    refused = Rejected("devices.not_opened", detail=NO_MICROPHONE)
    for sent in (ChooseDevices("default"), ChooseDevices("default", "Phones")):
        done = _chose(cable, sent)
        assert (done.rejected, done.state[DevicesState].chosen_mic) == (refused, CABLE)
        assert done.effects == (OpenDevices(CABLE, "default"),)
        unplugged = replace(cable, inputs=())
        assert _chose(unplugged, sent).rejected is None


def test_a_start_with_no_microphone_opens_one_that_the_first_list_has() -> None:
    alone = devices_opened_at_start(State(), DevicesOpenedAtStart(None, "Phones"))
    assert w.said(alone.state) == NO_MIC
    for inputs, opens in (((CABLE,), ()), (("Mic",), (DEFAULTS,))):
        listed = DeviceListChanged(inputs, ("Phones",), None, "Phones")
        assert device_list_changed(alone.state, listed).effects == opens


def test_an_open_with_no_microphone_and_a_newer_one_on_its_way_brings_no_message() -> (
    None
):
    asked = State().put(track_open(track_open(ALONE)))
    left = replace(ALONE, mics_waiting=(OPENING,))
    assert _alone(asked, DEFAULTS) == Outcome(State().put(left))
