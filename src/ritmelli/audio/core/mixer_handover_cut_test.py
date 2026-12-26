from ritmelli.audio.core.mixer_handover_test import TwoDecks, start
from ritmelli.audio.messages import (
    BLOCK,
    RATE,
    Continue,
    Continued,
    HandedOver,
    Held,
    Hold,
    Jump,
    Load,
    Loop,
    Moved,
    SpliceDone,
    Started,
    Starved,
    Unload,
)

STARTED = Started(1, BLOCK, 0.0)
HANDED = HandedOver(2, 2 * BLOCK, 29.98, BLOCK / RATE)


def overlapping() -> TwoDecks:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 1, 1))
    rig.write((0.375, 29.98), (0.625, 29.99))
    rig.mixer.render()
    rig.put(0, 0.125)
    rig.put(1, 0.75)
    assert rig.heard(2) == [0.125, 0.375]
    return rig


def loaded_in_the_overlap(deck: int) -> None:
    rig = overlapping()
    rig.inbox.append(Load(3, deck, 3, 40.0))
    assert rig.heard(1) == [0.0]
    rig.put(deck, 0.25)
    assert (rig.heard(1), rig.mixer.seconds) == ([0.25], 40.0 + BLOCK / RATE)
    cut = SpliceDone(2, 3 * BLOCK, 29.98, False)
    assert list(rig.outbox) == [STARTED, HANDED, cut, Started(3, 4 * BLOCK, 40.0)]


def test_a_load_of_the_outgoing_deck_in_the_overlap_puts_it_on_air() -> None:
    loaded_in_the_overlap(0)


def test_a_load_of_the_deck_on_air_in_the_overlap_plays_only_the_new_track() -> None:
    loaded_in_the_overlap(1)


def test_a_hold_of_the_outgoing_deck_holds_the_splice_at_its_second() -> None:
    rig = overlapping()
    rig.inbox.append(Hold(3, 0))
    assert rig.heard(1) == [0.0]
    rig.inbox.append(Continue(4, 0))
    assert rig.heard(1) == [0.625]
    held, going = Held(3, 3 * BLOCK, 29.98), Continued(4, 4 * BLOCK, 29.98)
    assert list(rig.outbox) == [STARTED, HANDED, held, going]


def test_a_jump_in_the_overlap_cuts_the_splice_and_plays_from_its_second() -> None:
    rig = overlapping()
    rig.inbox.append(Jump(3, 1, 3, 50.0))
    assert rig.heard(1) == [0.0]
    rig.put(1, 0.25)
    assert (rig.heard(1), rig.mixer.seconds) == ([0.25], 50.0 + BLOCK / RATE)
    cut = SpliceDone(2, 3 * BLOCK, 29.98, False)
    assert list(rig.outbox) == [STARTED, HANDED, cut, Moved(3, 4 * BLOCK, 50.0)]


def test_a_jump_load_or_unload_of_the_outgoing_deck_cancels_the_armed_one() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 2, 2))
    rig.write((0.375, 29.98))
    rig.mixer.render()
    rig.put(0, 0.125)
    assert rig.heard(1) == [0.125]
    rig.inbox.append(Jump(3, 0, 3, 10.0))
    assert rig.heard(1) == [0.0]
    rig.put(0, 0.25, 0.25, 0.25)
    assert rig.heard(3) == [0.25, 0.25, 0.25]
    again = [start(4, 9, 9), Load(5, 0, 5, 0.0), start(6, 9, 9), Unload(7, 0)]
    rig.inbox.extend(again)
    rig.mixer.render()
    jumped = SpliceDone(2, 2 * BLOCK, 30.0, False)
    loaded = SpliceDone(4, 6 * BLOCK, 30.0, False)
    unloaded = SpliceDone(6, 6 * BLOCK, 30.0, False)
    moved = Moved(3, 3 * BLOCK, 10.0)
    assert list(rig.outbox) == [STARTED, jumped, moved, loaded, unloaded]


def test_a_repeat_on_before_the_handover_cancels_the_armed_one() -> None:
    rig = TwoDecks(Load(1, 0, 1, 0.0), start(2, 1, 1), Loop(False))
    rig.write((0.375, 29.98))
    rig.mixer.render()
    rig.put(0, 0.125)
    rig.decks[0].end(1, BLOCK)
    rig.inbox.append(Loop(True))
    assert rig.heard(2) == [0.125, 0.0]
    starved = Starved(1, 2 * BLOCK)
    assert list(rig.outbox) == [SpliceDone(2, BLOCK, 30.0, False), STARTED, starved]
