from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    Ended,
    Fed,
    Load,
    Loop,
    MusicGain,
    Started,
    Starved,
)


def heard(parts: Parts, blocks: int) -> list[float]:
    return [float(parts.mixer.render().game[-1, 0]) for _ in range(blocks)]


def test_repeat_on_asks_for_second_0_while_blocks_remain_and_never_ends() -> None:
    parts = Parts(MusicGain(1.0), Load(1, 0, 1, 0.0), Loop(True))
    parts.mixer.render()
    parts.put(0.25, 0.5)
    parts.deck.end(1, 2 * BLOCK)
    assert heard(parts, 1) == [0.25]
    assert parts.deck.clear_end()
    parts.put(0.75)
    assert heard(parts, 3) == [0.5, 0.75, 0.0]
    assert list(parts.outbox) == [Started(1, BLOCK, 0.0), Starved(1, 4 * BLOCK)]


def test_repeat_on_after_the_end_was_marked_starves_then_plays_again() -> None:
    parts = Parts(MusicGain(1.0), Load(2, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(0.5)
    parts.deck.end(1, BLOCK)
    assert heard(parts, 1) == [0.5]
    parts.inbox.append(Loop(True))
    assert heard(parts, 1) == [0.0]
    assert parts.deck.clear_end() and not parts.deck.ended
    assert heard(parts, 1) == [0.0]
    parts.put(0.25)
    assert heard(parts, 1) == [0.25]
    starved = Starved(2, 2 * BLOCK)
    assert list(parts.outbox) == [Started(2, BLOCK, 0.0), starved, Fed(2)]


def test_repeat_off_after_the_pass_from_0_says_ended_once_at_its_end() -> None:
    parts = Parts(MusicGain(1.0), Load(3, 0, 1, 0.0), Loop(True))
    parts.mixer.render()
    parts.put(0.5)
    parts.deck.end(1, BLOCK)
    assert heard(parts, 1) == [0.5]
    assert parts.deck.clear_end()
    parts.put(0.25)
    parts.deck.end(1, BLOCK)
    parts.inbox.append(Loop(False))
    assert heard(parts, 2) == [0.25, 0.0]
    parts.put(0.75)
    assert heard(parts, 1) == [0.0]
    ended = Ended(3, 3 * BLOCK, BLOCK / RATE)
    assert list(parts.outbox) == [Started(3, BLOCK, 0.0), ended]


def test_repeat_on_after_ended_leaves_the_deck_at_its_end() -> None:
    parts = Parts(MusicGain(1.0), Load(4, 0, 1, 0.0))
    parts.mixer.render()
    parts.put(0.5)
    parts.deck.end(1, BLOCK)
    assert heard(parts, 2) == [0.5, 0.0]
    parts.inbox.append(Loop(True))
    assert heard(parts, 1) == [0.0]
    assert not parts.deck.clear_end()
    ended = Ended(4, 2 * BLOCK, BLOCK / RATE)
    assert list(parts.outbox) == [Started(4, BLOCK, 0.0), ended]


def test_a_load_turns_the_repeat_off() -> None:
    parts = Parts(MusicGain(1.0), Load(5, 0, 1, 0.0), Loop(True))
    parts.mixer.render()
    parts.inbox.append(Load(6, 0, 2, 0.0))
    parts.mixer.render()
    parts.put(0.5)
    parts.deck.end(2, BLOCK)
    assert heard(parts, 2) == [0.5, 0.0]
    assert not parts.deck.clear_end()
    ended = Ended(6, 3 * BLOCK, BLOCK / RATE)
    assert list(parts.outbox) == [Started(6, 2 * BLOCK, 0.0), ended]


def test_a_cut_pass_from_0_ends_there_and_the_pass_before_keeps_its_second() -> None:
    parts, seconds = Parts(Load(7, 0, 1, 5.0), Loop(True)), list[float]()
    parts.mixer.render()
    parts.put(0.5, 0.5)
    parts.deck.again(1)
    parts.put(0.25)
    parts.deck.cut_generation = 1
    parts.deck.end(1, BLOCK - 1)
    for _ in range(4):
        parts.mixer.render()
        seconds.append(round(parts.deck.seconds, 5))
    cut = (BLOCK - 1) / RATE
    assert seconds == [5.01, 5.02, round(cut, 5), round(cut, 5)]
    ended = Ended(7, 4 * BLOCK, cut)
    assert list(parts.outbox) == [Started(7, BLOCK, 5.0), ended]
