from collections.abc import Iterable, Iterator
from unittest.mock import patch

import pytest

from ritmelli.audio import effects as fx
from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.run import mute_voice, send_test_tone
from ritmelli.ports.sound_device import effects
from ritmelli.ports.sound_device.reopen_ring_test import BACK, LOST, Game, on_call
from ritmelli.ports.sound_device.reopen_ring_test import game as game
from ritmelli.ports.sound_device.start_test import layout as layout


@pytest.mark.parametrize("game", ["failed"], indirect=True)
def test_muted_as_a_game_joins_before_or_during_a_try(game: Game) -> None:
    mute_voice(fx.MuteVoice(on=True), game.posted.append)
    for before in (True, False):
        for target in (123, None, 0):
            assert game.lap(0) == 0
            game.owners[0] = before
            game.reopen(lambda: (game.lap(), game.read()), target)
            game.read()
        assert game.sounds[0].opening == 0
    assert game.heard == [(0, 0, 1), *[(1, 123, 1)] * 4, (0, 0, 1)] * 2
    mute_voice(fx.MuteVoice(on=False), game.posted.append)
    assert game.lap(0) == 0 and game.record["sem_voz"][0] == 1


def test_only_readers_active_after_opening_start_recovery(game: Game) -> None:
    with patch.object(Ring, "heartbeat", on_call(lambda: game.owners.put(0, 2))):
        assert game.lap() == 1 and game.told() == [BACK]
    assert game.lap(0) == 0 and len(game.reopen(game.lap)) == 2
    assert game.told() == [] and game.lap(3) == 1
    game.reopen(lambda: game.read(4, ms=1))

    with patch.object(Ring, "_alive", on_call(lambda: game.owners.put(0, 0) or [0])):
        assert game.lap() == 1
    assert game.told(0) == [] and game.lap(5) == 1
    send_test_tone(tone := fx.SendTestTone(), game.posted.append)
    assert game.lap(0) == 0 and game.told(0) == [BACK, LOST, fx.ToneSent(tone, 0)]
    assert game.told(8) == [BACK]
    game.reopen(game.lap)
    game.slots["batida"][0] += 1
    assert game.told(8) == [BACK] and game.told(0) == [LOST]

    def release() -> list[int]:
        owner, game.owners[0] = game.owners[0], 0
        return [0] if owner else []

    with patch.object(Ring, "_alive", on_call(release)):
        assert game.lap(9) == 1
    assert game.told() == [BACK] and game.told(0) == [LOST]
    send_test_tone(tone, game.posted.append)
    with patch.object(Ring, "readers", side_effect=OSError()):
        game.lap()
    game.owners[0] = 2
    with patch.object(Ring, "_alive", on_call(release)):
        assert game.sounds[0].retry_tone() == 0
    assert game.told(0) == [fx.ToneSent(tone, 1)]
    for target in (123, 0):
        assert game.told(7) == [BACK] and game.lap(0) == 0
        game.sounds[0].switch_during_loss(game, target)
        assert game.told(0) == [] and game.record["alvo"][0] == target


def test_a_tone_counts_its_block_without_changing_recovery(game: Game) -> None:
    game.reopen(lambda: game.lap(1))
    game.slots["batida"][1:] += 1
    assert game.told(1) == []
    tone, queued, changes = fx.SendTestTone(), Ring.queued, iter(((1, 2), (0, 0)))

    def after_first_block(ring: Ring) -> int:
        if (frames := queued(ring)) == BLOCK:
            game.owners[0], game.owners[2] = next(changes)
            send_test_tone(tone, game.posted.append)
        return frames

    with patch.object(Ring, "queued", after_first_block):
        for _ in range(2):
            game.slots["lido"][:] = game.record["escrito"][0]
            game.lap(1, 0, 0)
    assert game.told(0) == [BACK, fx.ToneSent(tone, 2), fx.ToneSent(tone, 0), LOST]

    def handover(slots: Iterable[object]) -> Iterator[tuple[int, object]]:
        for index, slot in enumerate(slots):
            if index == 1 and game.slots["lido"][0] < game.record["escrito"][0]:
                game.owners[0] = 0
                game.slots["batida"][2] = NOW
            yield index, slot

    game.slots["lido"][:] = game.record["escrito"][0]
    game.slots["batida"][2] = NOW - game.layout.constants["MICFX_BATIDA_MS"] - 1
    send_test_tone(tone, game.posted.append)
    with patch("ritmelli.audio.ring.enumerate", handover, create=True):
        assert game.lap(1, 0, 2) == 1
    assert game.told() == [BACK, fx.ToneSent(tone, 1)]
    assert game.owners[0] == 0 and game.lap() == 1


def test_a_move_tells_only_the_loss_on_the_new_mic(game: Game) -> None:
    sound, snapshot = game.sounds[0], game.sounds[0].snapshot
    assert snapshot is not None
    sound.snapshot = lambda: snapshot() if sound.mapping.locked() else pytest.fail()
    with sound.mapping:
        saved = snapshot()
    assert game.told(1, 1) == [BACK] and saved.readers() == ()

    def switch(*_: object) -> None:
        game.reopen(lambda: None, 1)
        game.slots["batida"][0] += 10

    with patch.object(Ring, "session_voice", switch):
        assert game.lap() == 1 and game.record["batida_app"][0] == NOW
    game.slots["batida"][2:] += 1
    assert game.told(1, 1) == [] and game.told(1, 1, 2) == [BACK]
    assert game.told(1, 0, 0) == [LOST] and game.told(1, 1) == [BACK]
    sound.snapshot = pytest.fail
    assert isinstance(game.reopen(game.lap, 0)[0], effects.DevicesOpened)
    game.slots["ep"][0] = 0
    assert game.told(1, 1) == [] and game.closed == 0
