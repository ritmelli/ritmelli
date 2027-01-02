import math
import os
from dataclasses import replace
from functools import partial
from pathlib import Path
from queue import SimpleQueue

import pytest

from ritmelli.audio import run
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.effects import (
    DrawWaveform,
    LoadDeck,
    SeekDeck,
    SwapStream,
    WaveformDrawn,
    WaveformFailed,
)
from ritmelli.audio.feeder import Decoder, Feed, Feeder
from ritmelli.audio.feeder_keep_test import Polls, drained
from ritmelli.audio.feeder_swap_test import Clicks, full
from ritmelli.audio.feeder_test import Frozen, Tape, feeding, opener
from ritmelli.audio.messages import RATE
from ritmelli.audio.run_test import attached as recorded
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import A, attached, encoded
from ritmelli.audio.sound_test import drawer
from ritmelli.audio.waveform import Waveforms, columns
from ritmelli.audio.waveform_test import noise
from ritmelli.kernel import Event


@pytest.mark.parametrize("keep", [True, False])
def test_only_a_recommendation_keeps_columns_from_a_complete_file(
    request: pytest.FixtureRequest, keep: bool
) -> None:
    audio = noise(1.2, 7)
    tape = Tape(audio, None)
    events = SimpleQueue[Event]()
    attached(request, opener(tape), drawer(), list[Event]().append).start()
    ref = "youtube:abcdefghijk"
    load = LoadDeck("track.webm", 0.0, False, -10.0, ref, keep_waveform=keep)
    run.load_deck(load, events.put)
    assert tape.closed.wait(1)
    asked = DrawWaveform(ref, kept=True)
    run.draw_waveform(asked, events.put)
    answer = events.get(timeout=1)
    if keep:
        assert answer == WaveformDrawn(
            asked, encoded(columns(audio.mean(axis=1), RATE))
        )
    else:
        assert answer == WaveformFailed(asked, "no waveform of the stream was kept")


def test_a_seek_after_saving_a_recommendation_leaves_its_waveform_alone() -> None:
    sound, posted = recorded()
    ref = "youtube:abcdefghijk"
    load = LoadDeck("next.webm", 0.0, False, None, ref, keep_waveform=True)
    run.load_deck(load, posted.append)
    run.swap_stream(SwapStream("shelf.webm", 180.0), posted.append)
    run.seek_deck(SeekDeck(30.0), posted.append)
    assert sound.calls[-2] == Feed(2, "shelf.webm", 30.0, False, False, ref)


@pytest.mark.parametrize("source", ["https://a", "next.webm"])
def test_only_a_live_read_keeps_drawing_past_a_swap_to_the_shelf(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    polls, deck, clicks = Polls(monkeypatch), Deck(2), Clicks(4)
    deck.switch(1, 0.0)
    waves, ref = Waveforms(), "youtube:abcdefghijk"
    feeder = Feeder(deck, clicks, 2, 2, {}, waves)
    with feeding(feeder):
        feeder.ask(Feed(1, source, 0.0, False, True, ref, keep_waveform=True))
        assert polls.until(partial(full, deck)) and polls.passed(1)
        feeder.swap(Feed(1, "shelf.webm", 0.0, False, True, ref), math.inf)
        assert [value(deck), value(deck)] == [0.0, 1.0]
        assert polls.until(lambda: len(clicks.opened) == 3)
        feeder.set_repeat(False)
        assert polls.until(partial(drained, deck, []))
    assert clicks.opened[-1] == ("shelf.webm", 0)
    assert (waves.get(ref) is None) == (source == "next.webm")


def test_a_drawing_that_ends_late_serves_the_next_asks_until_its_file_changes(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now, events, held = [0.0], SimpleQueue[Event](), Frozen()
    monkeypatch.setattr("ritmelli.audio.sound.time.monotonic", lambda: now[0])
    audios = [noise(0.5, seed) for seed in range(5)]
    tapes = [*(Tape(audio, None) for audio in audios), held]

    def slow(file: str) -> Decoder:
        now[0] += 60.0
        if len(tapes) == 3:
            os.utime(file, (0, 3))
        return tapes.pop(0)

    attached(request, opener(), slow, list[Event]().append).start()

    def answer(file: Path, text: str, changed: int) -> Event:
        file.write_text(text, "utf-8")
        os.utime(file, (0, changed))
        run.draw_waveform(DrawWaveform(str(file), wait=10.0), events.put)
        return replace(events.get(timeout=1), of=A)

    mix, other = tmp_path / "mix.webm", tmp_path / "other.webm"
    first, same_size, longer = (mix, "a", 1), (mix, "a", 2), (mix, "ab", 2)
    files = first, (other, "a", 1), first, first, same_size, longer, (mix, "ab", 3)
    answers = [answer(*file) for file in files]
    run.draw_waveform(DrawWaveform("held.webm"), events.put)
    assert held.reading.wait(1)
    answers.append(answer(*files[-1]))
    assert answers == [
        WaveformDrawn(A, encoded(columns(audios[each].mean(axis=1), 12000)))
        for each in (0, 1, 0, 0, 2, 3, 4, 4)
    ]
