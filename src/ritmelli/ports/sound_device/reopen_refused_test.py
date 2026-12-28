from contextlib import ExitStack
from unittest.mock import patch

import pytest

from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_filter_reader_back import filter_reader_back
from ritmelli.features.devices.on_filter_reader_lost import filter_reader_lost
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Waited
from ritmelli.ports.sound_device import effects, wasapi_test
from ritmelli.ports.sound_device.reopen_ring_test import BACK, LOST, Game, game
from ritmelli.ports.sound_device.start_test import UMC, layout as layout
from ritmelli.ports.sound_device.wasapi_test import HEADSET_OUT, REFUSED


def refused(game: Game) -> effects.DevicesFailed:
    failed = effects.DevicesFailed(game.request, REFUSED)
    assert game.reopen(lambda: None, None) == [failed]
    return failed


def returning(game: Game, join: str) -> effects.DevicesFailed:
    game.owners[0] = 7
    if join == "before":
        return refused(game)

    def opening(**settings: object) -> wasapi_test.Stream:
        assert game.lap() == 1
        return wasapi_test.Sd.OutputStream(game.sd, **settings)

    def counting() -> list[int]:
        intercept.close()
        failures.append(refused(game))
        return [0]

    if join == "overlap":
        failures = list[effects.DevicesFailed]()
        with ExitStack() as intercept:
            intercept.enter_context(patch.object(Ring, "_alive", side_effect=counting))
            assert game.lap() == 1
        return failures[0]
    with patch.object(game.sd, "OutputStream", opening):
        return refused(game)


def late_block(game: Game, owner: int) -> effects.DevicesFailed:
    def opening(**settings: object) -> wasapi_test.Stream:
        assert game.sd.streams[-1].state == "open" and game.lap(owner) == 1
        return wasapi_test.Sd.OutputStream(game.sd, **settings)

    with patch.object(game.sd, "OutputStream", opening):
        failed = refused(game)
    assert game.sd.streams[-1].state == "closed"
    game.slots["batida"][0] += 10
    game.slots["lido"][0] += BLOCK
    assert game.lap() == 1
    game.slots["batida"][0] += 15
    assert game.told(0) == []
    return failed


def test_a_refused_headphone_choice_keeps_the_live_reader(game: Game) -> None:
    assert game.told(1) == [BACK]
    lane = "devices.choose_headphones"
    game.request = effects.OpenDevices(UMC, HEADSET_OUT, lane=lane)
    refused(game)
    assert game.lap() == 1 and game.told() == []


@pytest.mark.parametrize("join", ["absent", "before", "overlap", "during"])
def test_only_a_return_restarts_the_short_wait(game: Game, join: str) -> None:
    devices = DevicesState(
        UMC, HEADSET_OUT, UMC, HEADSET_OUT, inputs=(UMC,), outputs=(HEADSET_OUT,)
    )
    state = State().put(devices).put(PlaybackState())
    assert game.told(1) == [BACK] and game.told(0) == [LOST]
    lost = filter_reader_lost(state, LOST)
    state, timers = lost.state, lost.effects
    times = list[float]()
    while timers and len(times) < 4:
        [timer] = timers
        times.append((times[-1] if times else 0) + timer.seconds)
        attempt = waited(state, Waited(timer, ""))
        request, timers = attempt.effects[0], attempt.effects[1:]
        game.request = request
        game.slots["batida"][0] = NOW + int(times[-1] * 1000) - 1
        game.slots["taxa"][0] = RATE
        game.slots["lido"][0] = game.record["escrito"][0]
        if times[-1] == 70 and join != "absent":
            failed = returning(game, join)
            state = devices_failed(attempt.state, failed).state
            assert game.told() == [BACK, LOST] and game.told(0) == []
            back = filter_reader_back(state, BACK)
            lost = filter_reader_lost(back.state, LOST)
            state, timers = lost.state, lost.effects
        else:
            if join in ("absent", "before"):
                failed = late_block(game, len(times) + 10)
            else:
                failed = refused(game)
            state = devices_failed(attempt.state, failed).state
    assert times == ([10, 40, 70] if join == "absent" else [10, 40, 70, 80])
    assert bool(timers) == (join != "absent")
