import threading
from queue import SimpleQueue
from typing import override

import pytest

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Decoder, Feed, Feeder
from ritmelli.audio.feeder_keep_test import Polls
from ritmelli.audio.feeder_test import Tape, feeding, music, opener
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.loudness_level_test import Measures, Stalls
from ritmelli.audio.messages import BLOCK, RATE


class Polled(Deck):
    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self.polls: SimpleQueue[bool] = SimpleQueue()

    @override
    def clear_end(self) -> bool:
        cleared = super().clear_end()
        self.polls.put(cleared)
        return cleared


def test_repeat_in_the_feed_plays_the_track_again_from_0_with_no_end() -> None:
    deck = Deck(4)
    deck.switch(1, 2.0)
    opened: list[float] = []
    third = threading.Event()

    def open_decoder(stream: str, seconds: float) -> Decoder:
        opened.append(seconds)
        if len(opened) == 3:
            third.set()
        return Tape(music(1.0, 2.0), None)

    feeder = Feeder(deck, open_decoder, 4, 4, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 2.0, False, True))
        assert third.wait(1)
    played = [(value(deck), deck.seconds) for _ in range(5)]
    step = BLOCK / RATE
    assert opened == [2.0, 0.0, 0.0] and not deck.ended
    assert played == [
        (1.0, 2.0 + step),
        (2.0, 2.0 + 2 * step),
        (1.0, step),
        (2.0, 2 * step),
        (None, 2 * step),
    ]


def test_a_marked_end_waits_for_the_rewind_and_a_silent_pass_ends_the_track() -> None:
    deck = Polled(4)
    deck.switch(1, 0.0)
    last = Tape(music(), None)
    feeder = Feeder(
        deck, opener(Tape(music(1.0), None), Tape(music(2.0), None), last), 4, 4, {}
    )
    feeder.set_repeat(True)
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert not deck.polls.get(timeout=1)
        feeder.set_repeat(True)
        assert value(deck) == 1.0
        assert not any(deck.polls.get(timeout=1) for _ in range(3))
        deck.rewind()
        assert last.closed.wait(1)
    assert [value(deck), value(deck)] == [2.0, None]
    assert deck.failed == "the decoder gave no audio"


def test_the_rewind_of_one_end_leaves_the_next_end_marked() -> None:
    deck = Polled(4)
    deck.switch(1, 0.0)
    third = Tape(music(3.0), None)
    feeder = Feeder(
        deck, opener(Tape(music(1.0), None), Tape(music(2.0), None), third), 4, 4, {}
    )
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert not deck.polls.get(timeout=1)
        assert value(deck) == 1.0
        deck.rewind()
        while not deck.polls.get(timeout=1):
            pass
        assert not any(deck.polls.get(timeout=1) for _ in range(3))
        assert value(deck) == 2.0
        deck.rewind()
        assert third.closed.wait(1)
    assert value(deck) == 3.0


@pytest.mark.parametrize("late,cut", ((False, False), (True, True)))
def test_a_stream_that_repeats_gets_one_whole_measure_and_one_more_only_when_cut(
    monkeypatch: pytest.MonkeyPatch, late: bool, cut: bool
) -> None:
    deck, levels = Measures(250), [-20.0, -14.0]
    monkeypatch.setattr("ritmelli.audio.feeder.Loudness.lufs", levels.pop)
    deck.switch(1, 0.0)
    last = Tape(music(), None)
    passes = [Tape(tone(1.0, 0.5), None) for _ in range(2)]
    feeder = Feeder(deck, opener(*passes, last), 250, 250, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "https://a", 0.0, True, not late, retry_before=1.0 + cut))
        assert passes[0].closed.wait(1)
        feeder.set_repeat(True)
        deck.rewind()
        assert last.closed.wait(1)
    wholes = [n for n, _, _, whole in deck.measures if whole]
    assert (wholes, len(levels)) == ([100], 1 - cut)


def test_a_repeat_pass_lets_go_of_the_list_and_reads_at_the_pace_of_the_deck(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck = Polls(monkeypatch), Deck(2)
    deck.switch(1, 0.0)
    second = Stalls(music(2.0, 3.0, 4.0))
    feeder = Feeder(deck, opener(Tape(music(1.0), None), second), 2, 2, {})
    feeder.keep(1)
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, True))
        assert polls.passed(2)
        kept = feeder.kept()
        feeder.halt()
        assert second.closed.wait(1)
    assert (kept, second.reading.is_set()) == (None, False)
