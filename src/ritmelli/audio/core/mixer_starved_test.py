from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    Continue,
    Continued,
    Fed,
    Hold,
    Jump,
    Load,
    Moved,
)


def test_a_continue_after_a_jump_of_a_deck_not_starved_says_nothing_more() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.play(0.5)
    parts.inbox.extend([Hold(2, 0), Jump(3, 0, 2, 30.0), Continue(4, 0)])
    parts.mixer.render()
    assert parts.outbox[-1] == Continued(4, 2 * BLOCK, 30.0)


def test_a_jump_of_a_starved_deck_says_fed_at_its_first_block() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.play(0.5)
    parts.mixer.render()
    parts.inbox.append(Jump(2, 0, 2, 30.0))
    parts.mixer.render()
    parts.play(0.5)
    assert list(parts.outbox)[2:] == [Moved(2, 4 * BLOCK, 30.0), Fed(1)]
