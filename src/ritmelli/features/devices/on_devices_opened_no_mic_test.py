from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices import on_devices_opened_at_start as at_start
from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.track_open import OPENING, track_open
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Rejected, Result, State
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run

CABLE = "CABLE Output"
NO_MIC = ("devices.missing_mic_none", dict[str, object]())
ALONE = w.DevicesState(
    active_headphones="Phones",
    outputs=("Phones", "Speakers"),
    default_output="Phones",
    list_read=True,
)
UNSEEN = replace(ALONE, inputs=("Mic",))
RETRY = replace(w.DEFAULTS, lane="devices.retry")


def _alone(state: State, asked: w.sound.OpenDevices) -> Outcome[Result]:
    return w.devices_opened(state, w.sound.DevicesOpened(asked, None, "Phones"))


def _chose(devices: w.DevicesState, sent: ChooseDevices) -> Outcome[Result]:
    asked = run(devices, sent)
    assert isinstance(asked.reply_on, w.sound.OpenDevices)
    return _alone(asked.state, asked.reply_on)


def test_with_no_microphone_a_choice_of_headphones_opens_them_and_is_saved() -> None:
    for before in replace(ALONE, active_mic="Mic"), replace(ALONE, inputs=(CABLE,)):
        done = _chose(before, ChooseDevices(headphones="Phones"))
        assert done.rejected is None and done.effects == (
            SaveSettings("devices.chosen_mic", "default"),
            SaveSettings("devices.chosen_headphones", "Phones"),
        )
        assert done.state[w.DevicesState].active_mic is None
        assert w.said(done.state) == NO_MIC
        assert waited(done.state, ENDED) == Outcome(done.state)


def test_a_listed_microphone_that_did_not_open_is_tried_again() -> None:
    for inputs in (("Mic",), (CABLE, "")):
        listed = replace(ALONE, inputs=inputs, list_reopens=1, reader_lost=True)
        state, asked = State().put(track_open(listed)), w.DEFAULTS
        for _ in range(1, int(LIST_TRIES)):
            done = _alone(state, asked)
            again = waited(done.state, ENDED)
            assert (done.effects, again.effects) == ((ENDED.of,), (RETRY,))
            assert w.said(done.state) == NO_MIC
            state, asked = again.state, RETRY
        last = _alone(state, asked)
        ended = last.state[w.DevicesState]
        assert (last.effects, ended.mics_waiting) == ((), ()) and ended.reader_lost
    chose = _chose(UNSEEN, ChooseDevices(headphones="Phones"))
    assert chose.effects[2:] == (ENDED.of,)
    assert _chose(UNSEEN, ChooseDevices("default")).rejected is not None


def test_the_default_microphone_chosen_with_none_gives_the_one_in_use_back() -> None:
    cable = replace(ALONE, chosen_mic=CABLE, active_mic=CABLE, inputs=(CABLE,))
    denied = Rejected("devices.not_opened", detail=w.sound.NO_MICROPHONE)
    for sent in (ChooseDevices("default"), ChooseDevices("default", "Phones")):
        done = _chose(cable, sent)
        assert (done.rejected, done.state[w.DevicesState].chosen_mic) == (denied, CABLE)
        assert done.effects == (w.sound.OpenDevices(CABLE, "default"),)
        unplugged = replace(cable, inputs=())
        assert _chose(unplugged, sent).rejected is None


def test_a_start_with_no_microphone_follows_what_the_first_lists_have() -> None:
    started = w.sound.DevicesOpenedAtStart(None, "Phones")
    alone = at_start.devices_opened_at_start(State(), started)
    assert w.said(alone.state) == NO_MIC
    cable = w.sound.DeviceListChanged((CABLE,), ("Phones",), CABLE, "Phones")
    buds = replace(cable, outputs=("Buds",), default_output="Buds")
    mic = replace(cable, inputs=("Mic",))
    unnamed = replace(cable, inputs=(CABLE, ""))
    lists = cable, buds, mic, unnamed
    opens = [w.device_list_changed(alone.state, each).effects for each in lists]
    assert opens == [(), *[(w.DEFAULTS,)] * 3]
    one_more = replace(mic, outputs=("Phones", "Buds"))
    assert w.device_list_changed(State().put(UNSEEN), one_more).effects == ()
    for inputs, opens in ((), (w.DEFAULTS,)), ((CABLE,), ()):
        half_read = replace(mic, inputs=inputs, default_input="Mic")
        half = w.device_list_changed(alone.state, half_read)
        assert w.device_list_changed(half.state, mic).effects == opens


def test_an_open_alone_with_a_newer_one_on_its_way_brings_no_message() -> None:
    asked = State().put(track_open(track_open(UNSEEN)))
    left = replace(UNSEEN, mics_waiting=(OPENING,))
    assert _alone(asked, w.DEFAULTS) == Outcome(State().put(left))
