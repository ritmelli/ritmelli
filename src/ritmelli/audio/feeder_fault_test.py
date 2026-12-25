import math
import threading
from functools import partial
from traceback import extract_tb
from typing import Any, override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Claims, Decoder, Feed, Feeder, QuickSoundBank
from ritmelli.audio.feeder_keep_test import Polls
from ritmelli.audio.feeder_stream_test import Failing
from ritmelli.audio.feeder_swap_test import full
from ritmelli.audio.feeder_test import Frozen, Tape, feeding, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer

type Told = list[dict[str, Any]]

SONG = r"C:\Users\fulano\Music\Nome Secreto.m4a"
LINK = "https://youtu.be/dQw4w9WgXcQ"
SAID = f"{SONG} {LINK} busca secreta tok_segredo"
PERSONAL = ("fulano", "Secreto", "dQw4w9WgXcQ", "secreta", "tok_segredo")


class Killed(Frozen):
    def __init__(self) -> None:
        super().__init__()
        self.failing = threading.Event()

    @override
    def read(self, frames: int) -> NDArray[np.float32] | None:
        super().read(frames)
        self.failing.set()
        raise RuntimeError(SAID)


def asked(generation: int, stream: str) -> Feed:
    return Feed(generation, stream, 0.0, False, False, "youtube:dQw4w9WgXcQ")


def told(recorded: Told) -> list[tuple[str, bool]]:
    assert not [each for each in PERSONAL if each in repr(recorded)]
    return [(each.get("where") or each["code"], each["opens"]) for each in recorded]


def decode(bank: QuickSoundBank, slot: int) -> None:
    before = {*threading.enumerate()}
    bank.load(slot, SONG, 15.0 + slot)
    for thread in {*threading.enumerate()} - before:
        thread.join(1)


def test_a_decoder_that_fails_on_a_deck_leaves_each_line_down_to_where_it_broke(
    recorded: Told,
) -> None:
    unopened, unread = OSError(SAID), TypeError(SAID)
    deck, broken = Failing(4), Tape(music(1.0), unread)
    feeder = Feeder(deck, opener(unopened, broken), 4, 4, {})
    with feeding(feeder):
        deck.switch(1, 0.0)
        feeder.ask(asked(1, SONG))
        assert deck.failing.wait(1)
        deck.switch(2, 0.0)
        feeder.ask(asked(2, LINK))
        assert broken.closed.wait(1)
    assert told(recorded) == [("feeder.open", True), ("feeder.read", True)]
    for each, error in zip(recorded, (unopened, unread), strict=True):
        lines = [(line["function"], line["line"]) for line in each["fault"]["frames"]]
        assert lines == [(at.name, at.lineno) for at in extract_tb(error.__traceback__)]


def test_a_decoder_that_a_skip_or_a_stop_cut_leaves_nothing(recorded: Told) -> None:
    skipped, stopped, opening = Killed(), Killed(), threading.Event()
    left: list[Decoder] = [stopped, skipped]

    def open_decoder(stream: str, seconds: float) -> Decoder:
        if left:
            return left.pop()
        feeder.halt()
        opening.set()
        raise OSError(SAID)

    feeder = Feeder(Deck(4), open_decoder, 4, 4, {})
    with feeding(feeder):
        feeder.ask(asked(1, LINK))
        assert skipped.reading.wait(1)
        feeder.ask(asked(2, LINK))
        assert stopped.reading.wait(1)
        feeder.halt()
        assert stopped.let_go.wait(1)
        feeder.ask(asked(3, SONG))
        assert opening.wait(1)
    assert recorded == []


def test_the_sound_that_closes_in_the_middle_of_a_read_leaves_nothing(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    decks = [Killed(), Killed()]

    class Late(threading.Event):
        @override
        def set(self) -> None:
            assert [killed.failing.wait(1) for killed in decks] == [True, True]
            super().set()

    monkeypatch.setattr("ritmelli.audio.sound.Event", Late)
    opened, heard = opener(*decks), Heard()
    sound = Sound(
        lambda: None, no_dll, opened, drawer(), 12000, Realtime(), heard, None, None
    )
    sound.start()
    for deck, killed in enumerate(decks):
        sound.feed(deck, asked(deck + 1, LINK))
        assert killed.reading.wait(1)
    sound.stop()
    assert recorded == []


def test_a_file_that_fails_a_swap_is_told_and_one_with_no_audio_opens_no_report(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    polls, deck = Polls(monkeypatch), Deck(2)
    deck.switch(1, 0.0)
    files = Tape(music(), OSError(SAID)), Tape(music(), None)
    feeder = Feeder(deck, opener(Tape(music(*range(6)), None), *files), 2, 2, {})
    with feeding(feeder):
        feeder.ask(asked(1, LINK))
        assert polls.until(partial(full, deck)) and polls.passed(1)
        for file in files:
            feeder.swap(asked(1, SONG), math.inf)
            value(deck)
            assert file.closed.wait(1)
    assert told(recorded) == [("feeder.swap", True), ("feeder.swap", False)]


def test_a_quick_sound_with_no_audio_is_told_apart_from_one_that_played(
    recorded: Told,
) -> None:
    played, empty = Tape(music(0.5), None), Tape(music(), None)
    cut = Tape(music(0.5), RuntimeError(SAID))
    decoders = opener(played, empty, cut, OSError(SAID))
    bank = QuickSoundBank(decoders, Claims(), 24, 512)
    each: list[list[tuple[str, bool]]] = []
    for slot in range(4):
        decode(bank, slot)
        each.append(told(recorded))
        recorded.clear()
    fault, silent = ("feeder.quick_sound", True), ("quick_sound.silent", False)
    assert each == [[], [silent], [fault], [fault, silent]]


def test_a_quick_sound_let_go_before_its_first_block_leaves_nothing(
    recorded: Told,
) -> None:
    tape = Tape(music(0.5), None)
    bank: QuickSoundBank = QuickSoundBank(
        lambda stream, seconds: bank.release(1) or tape, Claims(), 24, 512
    )
    decode(bank, 1)
    assert tape.closed.is_set() and recorded == []
