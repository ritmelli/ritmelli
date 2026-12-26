from ritmelli.audio.core.deck_test import block
from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    Continue,
    Continued,
    Ended,
    Failed,
    Fed,
    Held,
    Hold,
    Jump,
    Load,
    Measured,
    Moved,
    MusicGain,
    Started,
)


def test_on_an_empty_deck_hold_continue_and_jump_answer_at_once_at_0() -> None:
    parts = Parts(Hold(1, 0), Continue(2, 0), Jump(3, 0, 1, 5.0))
    parts.mixer.render()
    assert list(parts.outbox) == [
        Held(1, 0, 0.0),
        Continued(2, 0, 0.0),
        Moved(3, 0, 0.0),
    ]


def test_a_hold_while_loading_keeps_the_first_block_until_continue() -> None:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 7.0), Hold(2, 0))
    parts.mixer.render()
    parts.put(0.5)
    assert not parts.mixer.render().game.any()
    parts.inbox.append(Continue(3, 0))
    assert float(parts.mixer.render().game[-1, 0]) == 0.5
    assert list(parts.outbox) == [
        Held(2, 0, 7.0),
        Started(1, BLOCK, 7.0),
        Continued(3, 2 * BLOCK, 7.0),
    ]


def test_a_load_that_comes_paused_starts_silent_at_its_second() -> None:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 7.0, paused=True))
    parts.mixer.render()
    parts.put(0.5)
    assert not parts.mixer.render().game.any()
    parts.inbox.append(Continue(3, 0))
    assert float(parts.mixer.render().game[-1, 0]) == 0.5
    assert list(parts.outbox) == [
        Started(1, BLOCK, 7.0),
        Continued(3, 2 * BLOCK, 7.0),
    ]


def test_a_held_deck_that_fails_or_ends_with_no_block_says_so_once() -> None:
    parts = Parts(Load(1, 0, 1, 7.0), Hold(2, 0))
    parts.deck.fail(1, "the stream gave no audio")
    parts.mixer.render()
    parts.mixer.render()
    parts.inbox.append(Load(3, 0, 2, 5.0, paused=True))
    parts.deck.end(2, 0)
    parts.mixer.render()
    parts.mixer.render()
    failed = Failed(1, "the stream gave no audio")
    ended = Ended(3, 2 * BLOCK, 5.0)
    assert list(parts.outbox) == [Held(2, 0, 7.0), failed, ended]


def test_a_jump_that_reads_the_whole_measure_again_says_it_once() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.deck.measured(1, -14.0, 3.0, True)
    parts.mixer.render()
    parts.inbox.append(Jump(2, 0, 2, 16.0))
    parts.deck.measured(2, -14.0, 3.0, True)
    parts.mixer.render()
    parts.deck.measured(2, -40.0, 9.0, False)
    parts.mixer.render()
    measured = [event for event in parts.outbox if isinstance(event, Measured)]
    assert measured == [Measured(1, -14.0, True), Measured(1, -40.0, False)]


def test_a_held_deck_answers_a_bend_as_its_take_does() -> None:
    parts = Parts(Load(1, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(0.25, 0.25, 0.25)
    parts.mixer.render()
    parts.inbox.append(Hold(2, 0))
    played = parts.deck.offer(3, [block(0.5)] * 3, [0.0, 0.01, 0.02])
    parts.mixer.render()
    refused = parts.deck.answer(played)
    on_deck = parts.deck.offer(2, [block(0.5)] * 2, [0.01, 0.02])
    parts.mixer.render()
    accepted = parts.deck.answer(on_deck)
    assert (refused, accepted) == (False, True)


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
