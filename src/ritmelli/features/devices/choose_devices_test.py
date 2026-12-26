from dataclasses import replace

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.sound_device.effects import OpenDevices
from ritmelli.testing import run, sent

SENT = sent(ChooseDevices)
DESK = DevicesState("Mic", "Phones", inputs=("Mic", "Usb"), outputs=("Phones",))


def test_empty_headphones_open_no_headphones_with_the_mic_left_out() -> None:
    asked = OpenDevices("Mic", None, lane="devices.choose_headphones")
    assert run(DESK, ChooseDevices(headphones="")) == Outcome(
        State().put(replace(DESK, choosing=asked.lane, list_reopens=1)), reply_on=asked
    )


def test_a_device_left_out_and_missing_opens_the_windows_default() -> None:
    gone = replace(DESK, outputs=("Buds",), list_read=True)
    older = replace(gone, choosing="devices.choose_headphones")
    assert run(older, SENT) == Outcome(
        State().put(replace(gone, choosing="devices.choose_mic", list_reopens=1)),
        reply_on=OpenDevices("default", "default", lane="devices.choose_mic"),
    )


def test_an_empty_mic_is_refused_and_opens_nothing() -> None:
    refused = Rejected("devices.no_mic")
    assert run(DESK, ChooseDevices("")) == Outcome(State().put(DESK), rejected=refused)
