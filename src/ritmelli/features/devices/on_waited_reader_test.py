from dataclasses import asdict, replace

from ritmelli.audio.effects import FilterReaderBack, FilterReaderLost
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_failed_mic_alone_test import READER
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_no_headphones_test import HEADSET
from ritmelli.features.devices.on_filter_reader_back import filter_reader_back
from ritmelli.features.devices.on_filter_reader_lost import filter_reader_lost
from ritmelli.features.devices.on_filter_reader_lost_test import AGAIN, LOST
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_REOPENS
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Waited
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)


def _refused(state: State, asked: OpenDevices, blinks: list[object], /) -> State:
    failed = devices_failed(state, DevicesFailed(asked, "busy"))
    blinked = filter_reader_lost(failed.state, FilterReaderLost())
    blinks.append(blinked.effects)
    alone = DevicesOpened(replace(asked, headphones=None), "Mic", None)
    opened = devices_opened(blinked.state, alone)
    return filter_reader_back(opened.state, FilterReaderBack()).state


def test_the_turns_of_a_lost_reader_go_on_while_the_default_headphones_refuse() -> None:
    state = State().put(DevicesState(reader_lost=True, **asdict(HEADSET)))
    asked, blinks = list[object](), list[object]()
    for _ in range(int(READER_REOPENS)):
        turn = waited(state, Waited(AGAIN, ENDED.at))
        asked.append(turn.effects)
        tried = waited(_refused(turn.state, READER, blinks), ENDED)
        state = _refused(tried.state, replace(READER, lane="devices.retry"), blinks)
    assert asked == [(READER, AGAIN), (READER, AGAIN), (READER,)]
    assert blinks == [(), (), (), (), (LOST,), (LOST,)]
    assert waited(state, Waited(LOST, ENDED.at)).effects == ()


def test_headphones_that_open_on_a_turn_end_the_count_for_the_next_loss() -> None:
    refused = DevicesState(reader_reopens=1, active_mic="Mic", **asdict(HEADSET))
    turn = waited(State().put(refused), Waited(AGAIN, ENDED.at))
    opened = devices_opened(turn.state, DevicesOpened(READER, "Mic", "Phones"))
    assert waited(opened.state, Waited(AGAIN, ENDED.at)).effects == ()
    lost = filter_reader_lost(opened.state, FilterReaderLost())
    assert (lost.effects, lost.state[DevicesState].reader_reopens) == ((LOST,), 0)
