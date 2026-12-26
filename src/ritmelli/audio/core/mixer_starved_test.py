from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    AudioEvent,
    Continue,
    Continued,
    Fed,
    Hold,
    Jump,
    Load,
    Moved,
    Starved,
)

AGAIN = Starved(1, 4 * BLOCK)


def starved() -> Parts:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.play(0.5)
    parts.mixer.render()
    parts.outbox.clear()
    return parts


def said_after_continue(*jumps: Jump, came: tuple[float, ...] = ()) -> list[AudioEvent]:
    parts = starved()
    parts.inbox.extend([Hold(2, 0), *jumps])
    parts.mixer.render()
    parts.put(*came)
    parts.outbox.clear()
    parts.inbox.append(Continue(4, 0))
    parts.mixer.render()
    return list(parts.outbox)[1:]


def test_a_continue_says_starved_again_with_the_deck_still_empty() -> None:
    assert said_after_continue() == [AGAIN]


def test_a_continue_says_nothing_more_when_a_block_came_during_the_hold() -> None:
    assert said_after_continue(came=(0.5,)) == []


def test_a_continue_after_a_jump_of_the_held_deck_says_starved_again() -> None:
    assert said_after_continue(Jump(3, 0, 2, 30.0)) == [AGAIN]


def test_a_continue_after_a_jump_of_a_deck_not_starved_says_nothing_more() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.play(0.5)
    parts.inbox.extend([Hold(2, 0), Jump(3, 0, 2, 30.0), Continue(4, 0)])
    parts.mixer.render()
    assert parts.outbox[-1] == Continued(4, 2 * BLOCK, 30.0)


def test_a_jump_of_a_starved_deck_says_fed_at_its_first_block() -> None:
    parts = starved()
    parts.inbox.append(Jump(2, 0, 2, 30.0))
    parts.mixer.render()
    parts.play(0.5)
    assert list(parts.outbox) == [Moved(2, 4 * BLOCK, 30.0), Fed(1, 4 * BLOCK)]
