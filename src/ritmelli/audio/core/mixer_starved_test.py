from ritmelli.audio.core.mixer_jump_test import playing
from ritmelli.audio.messages import (
    BLOCK,
    Continue,
    Continued,
    Fed,
    Held,
    Hold,
    Jump,
    Moved,
    Starved,
)

HOLD = Hold(2, 0)
JUMP = Jump(3, 0, 2, 30.0)
CONTINUE = Continue(4, 0)


def test_a_continue_after_a_jump_of_a_deck_not_starved_says_nothing_more() -> None:
    plays, over = playing(), playing()
    over.mixer.render()
    over.deck.end(1, BLOCK)
    over.mixer.render()
    for parts in (plays, over):
        parts.inbox.extend([JUMP, HOLD, CONTINUE])
        parts.mixer.render()
        assert isinstance(parts.outbox[-1], Continued)


def test_a_starved_deck_resumed_then_moved_says_starved_until_a_block() -> None:
    for laps in ([[CONTINUE, JUMP]], [[CONTINUE], [JUMP]]):
        parts = playing()
        parts.mixer.render()
        for commands in [[HOLD], *laps]:
            parts.inbox.extend(commands)
            parts.mixer.render()
        parts.play(0.5)
        said = [type(event) for event in parts.outbox][2:]
        assert said == [Held, Continued, Starved, Moved, Fed]
