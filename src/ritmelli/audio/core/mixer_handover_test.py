from collections import deque

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import block
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.core.mixer_test import TUNING
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    AudioCommand,
    AudioEvent,
    CancelTransition,
    Continue,
    Continued,
    Ended,
    HandedOver,
    Held,
    Hold,
    Jump,
    Load,
    Loop,
    Moved,
    MusicGain,
    SpliceDone,
    Started,
    StartTransition,
    TransitionLate,
)


class TwoDecks:
    def __init__(self, *commands: AudioCommand) -> None:
        self.decks = (Deck(4), Deck(4))
        self.splice = Splice(4)
        self.inbox = deque[AudioCommand]([MusicGain(1.0), *commands])
        self.outbox = deque[AudioEvent]()
        self.mixer = Mixer(
            self.decks, self.splice, Levels(0.5), self.inbox, self.outbox, {}, *TUNING
        )

    def write(self, *blocks: tuple[float, float]) -> None:
        for index, (value, seconds) in enumerate(blocks):
            self.splice.write(index, block(value), seconds)
        self.splice.seal(9, len(blocks))

    def put(self, deck: int, *values: float) -> None:
        generation = self.decks[deck].generation
        assert all(self.decks[deck].put(generation, block(v)) for v in values)

    def heard(self, blocks: int) -> list[float]:
        return [float(self.mixer.render().game[96, 0]) for _ in range(blocks)]


def start(token: int, at_block: int, latest_block: int) -> StartTransition:
    return StartTransition(token, 0, 1, 8, 2, 5, 30.0, 0.0, at_block, latest_block, 9)


def test_the_handover_comes_at_its_block_counted_from_the_last_jump() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0))
    rig.write((0.375, 29.98), (0.625, 29.99))
    rig.mixer.render()
    rig.put(0, 0.125, 0.125)
    rig.heard(2)
    rig.inbox.extend([Jump(2, 0, 2, 10.0), start(3, 2, 1)])
    rig.mixer.render()
    rig.put(0, 0.25, 0.25, 0.25)
    assert rig.heard(4) == [0.25, 0.25, 0.375, 0.625]
    assert (rig.mixer.on_air, rig.mixer.seconds) == (1, 29.99)
    moved = Moved(2, 4 * BLOCK, 10.0)
    handed = HandedOver(3, 6 * BLOCK, 29.98, 10.0 + 2 * BLOCK / RATE)
    assert list(rig.outbox) == [Started(1, BLOCK, 0.0), moved, handed]


def test_the_end_of_the_outgoing_track_hands_over_before_its_block() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 5, 3))
    rig.write((0.375, 29.99))
    rig.mixer.render()
    rig.put(0, 0.125)
    rig.decks[0].end(1, BLOCK)
    assert rig.heard(1) == [0.125]
    assert rig.mixer.render().game[[0, 95, 96], 0].tolist() == [0.125, 0.125, 0.375]
    handed = HandedOver(2, 2 * BLOCK, 29.99, BLOCK / RATE)
    assert list(rig.outbox) == [Started(1, BLOCK, 0.0), handed]


def test_a_late_start_says_late_and_leaves_the_next_deck_alone() -> None:
    rig = TwoDecks(start(1, 3, 0), Load(2, 0, 1, 0.0))
    rig.mixer.render()
    rig.put(0, 0.125, 0.125)
    rig.decks[0].end(1, 2 * BLOCK)
    rig.mixer.render()
    rig.inbox.append(start(3, 3, 1))
    assert rig.heard(2) == [0.125, 0.0]
    rig.inbox.append(start(4, 9, 8))
    rig.mixer.render()
    ended = Ended(2, 3 * BLOCK, 2 * BLOCK / RATE)
    late = [TransitionLate(1), Started(2, BLOCK, 0.0), TransitionLate(3), ended]
    assert list(rig.outbox) == [*late, TransitionLate(4)]
    assert rig.decks[1].generation == 0


def test_a_hold_waits_the_handover_and_holds_the_splice_with_the_next_deck() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 1, 1))
    rig.write((0.375, 29.98), (0.625, 29.99))
    rig.mixer.render()
    rig.put(0, 0.125, 0.125)
    rig.heard(1)
    rig.inbox.append(Hold(3, 0))
    assert rig.heard(1) == [0.0]
    rig.inbox.append(Continue(4, 0))
    assert rig.heard(1) == [0.375]
    handed = HandedOver(2, 3 * BLOCK, 29.98, BLOCK / RATE)
    assert list(rig.outbox)[2:] == [handed, Continued(4, 3 * BLOCK, 29.98)]
    rig.inbox.append(Hold(5, 1))
    assert (rig.heard(1), rig.mixer.seconds) == ([0.0], 29.98)
    rig.inbox.append(Continue(6, 1))
    assert rig.heard(1) == [0.625]


def test_a_cancel_before_the_handover_lets_the_outgoing_deck_play_on() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 1, 1))
    rig.write((0.375, 29.98))
    rig.mixer.render()
    rig.put(0, 0.125, 0.125, 0.125)
    rig.inbox.extend([CancelTransition(7), CancelTransition(2), Hold(3, 1)])
    assert rig.heard(3) == [0.125, 0.125, 0.125]
    cancelled = SpliceDone(2, BLOCK, 30.0, False)
    assert list(rig.outbox) == [cancelled, Held(3, BLOCK, 0.0), Started(1, BLOCK, 0.0)]


def test_after_the_splice_the_next_deck_plays_and_ends_with_the_repeat_off() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), Loop(True), start(2, 1, 1))
    rig.write((0.375, 29.98), (0.625, 29.99))
    rig.mixer.render()
    rig.put(0, 0.125)
    rig.put(1, 0.75)
    rig.decks[1].end(2, BLOCK)
    assert rig.heard(2) == [0.125, 0.375]
    rig.inbox.append(CancelTransition(2))
    assert rig.heard(2) == [0.625, 0.75]
    rig.inbox.append(StartTransition(3, 1, 0, 9, 3, 0, 0.0, 0.0, 9, 6, 9))
    assert rig.heard(1) == [0.0]
    handed = HandedOver(2, 2 * BLOCK, 29.98, BLOCK / RATE)
    done = SpliceDone(2, 4 * BLOCK, 30.0, True)
    ended = Ended(8, 5 * BLOCK, 30.0 + BLOCK / RATE)
    late = TransitionLate(3)
    assert list(rig.outbox) == [Started(1, BLOCK, 0.0), handed, done, late, ended]
