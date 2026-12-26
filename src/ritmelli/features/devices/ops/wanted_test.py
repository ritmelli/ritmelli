from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State


def test_a_list_read_with_none_of_a_kind_opens_the_windows_default_for_it() -> None:
    no_mic = State().put(DevicesState("Mic", "", outputs=("Phones",)))
    no_phones = State().put(DevicesState("Mic", "Phones", inputs=("Mic",)))
    assert (wanted(no_mic).mic, wanted(no_phones).headphones) == ("default", "default")
