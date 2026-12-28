from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    Ended,
    Fed,
    Held,
    Hold,
    Jump,
    Load,
    Moved,
    MusicGain,
    Started,
    Starved,
    Unload,
)


def playing() -> Parts:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 0.0))
    parts.mixer.render()
    assert parts.play(0.25) == [0.25]
    return parts


def test_a_jump_while_held_stays_held_and_says_moved_at_once() -> None:
    parts = playing()
    parts.inbox.extend([Hold(2, 0), Jump(3, 0, 2, 30.0)])
    parts.mixer.render()
    parts.put(0.5)
    assert not parts.mixer.render().game.any()
    moved = Moved(3, 2 * BLOCK, 30.0)
    assert list(parts.outbox)[1:] == [Held(2, 2 * BLOCK, 0.01), moved]


def test_a_jump_while_playing_drops_the_kept_blocks_and_moves_at_its_first() -> None:
    parts = playing()
    parts.put(0.25)
    parts.inbox.append(Jump(2, 0, 2, 30.0))
    assert not parts.mixer.render().game.any()
    assert parts.play(0.5) == [0.5]
    assert list(parts.outbox) == [Started(1, BLOCK, 0.0), Moved(2, 3 * BLOCK, 30.0)]


def test_after_a_jump_the_end_is_the_load_s_and_a_jump_at_the_end_plays() -> None:
    parts = playing()
    parts.deck.decoded = 1, 98.0
    parts.inbox.append(Jump(2, 0, 2, 30.0))
    parts.mixer.render()
    assert parts.play(0.5) == [0.5]
    parts.deck.end(2, BLOCK)
    parts.mixer.render()
    parts.inbox.extend([Hold(3, 0), Jump(4, 0, 3, 10.0)])
    parts.mixer.render()
    assert parts.play(0.75) == [0.75]
    ended = Ended(1, 4 * BLOCK, 30.0 + BLOCK / RATE)
    held = Held(3, 5 * BLOCK, 30.0 + BLOCK / RATE)
    moves = [Moved(2, 3 * BLOCK, 30.0), ended, held, Moved(4, 6 * BLOCK, 10.0)]
    assert list(parts.outbox)[1:] == moves


def test_a_jump_that_reads_nothing_says_moved_then_ended_at_its_second() -> None:
    parts = playing()
    parts.inbox.append(Jump(2, 0, 2, 300.0))
    parts.deck.fail(2, "the decoder gave no audio")
    parts.mixer.render()
    moved, ended = Moved(2, 2 * BLOCK, 300.0), Ended(1, 2 * BLOCK, 300.0)
    assert list(parts.outbox)[1:] == [moved, ended]


def test_a_jump_replaced_before_its_first_block_says_moved_at_once() -> None:
    parts = playing()
    parts.inbox.extend([Jump(2, 0, 2, 5.0), Jump(3, 0, 3, 6.0)])
    parts.mixer.render()
    parts.inbox.append(Load(4, 0, 4, 0.0))
    parts.mixer.render()
    assert parts.play(0.5) == [0.5]
    parts.inbox.extend([Jump(5, 0, 5, 7.0), Unload(6, 0)])
    parts.mixer.render()
    assert list(parts.outbox)[1:] == [
        Moved(2, 2 * BLOCK, 5.0),
        Moved(3, 3 * BLOCK, 6.0),
        Started(4, 4 * BLOCK, 0.0),
        Moved(5, 5 * BLOCK, 7.0),
    ]


def test_a_playing_deck_says_starved_once_per_lack_and_fed_at_its_next_block() -> None:
    parts = playing()
    parts.mixer.render()
    parts.mixer.render()
    assert parts.play(0.5, 0.5) == [0.5, 0.5]
    parts.mixer.render()
    starved, again = Starved(1, 2 * BLOCK), Starved(1, 6 * BLOCK)
    assert list(parts.outbox)[1:] == [starved, Fed(1), again]
