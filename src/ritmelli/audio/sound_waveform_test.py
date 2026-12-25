from collections.abc import Callable
from queue import SimpleQueue
from typing import Any, override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.a_to_b_test import manual_playback
from ritmelli.audio.feeder import Decoder, Feed, OpenDecoder
from ritmelli.audio.feeder_test import Frozen, Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import Continue, Hold, Load
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.audio.waveform_test import noise

type Told = list[dict[str, Any]]

REF = "youtube:dQw4w9WgXcQ"
NEXT = "youtube:abcdefghijk"
STREAM = "https://youtu.be/dQw4w9WgXcQ"
FILE = r"C:\Users\fulano\Music\Nome Secreto.m4a"
REFUSED = "no waveform of the stream was kept"


class Severed(Frozen):
    @override
    def read(self, frames: int) -> NDArray[np.float32] | None:
        super().read(frames)
        raise ValueError("read of closed file")


class Rig:
    def __init__(
        self,
        request: pytest.FixtureRequest,
        monkeypatch: pytest.MonkeyPatch,
        fed: OpenDecoder,
        drawn: Callable[[str], Decoder],
    ) -> None:
        self._advance = manual_playback(monkeypatch)
        self.sound = Sound(
            lambda: None, no_dll, fed, drawn, 12000, Realtime(), Heard(), None, None
        )
        self.sound.start()
        request.addfinalizer(self.sound.stop)

    def load(self, deck: int, feed: Feed, tape: Tape) -> None:
        self.sound.feed(deck, feed)
        self.take(deck, feed, tape)

    def take(self, deck: int, feed: Feed, tape: Tape) -> None:
        self.sound.send(Load(feed.generation, deck, feed.generation, feed.seconds))
        self.sound.send(Hold(8, deck))
        self._advance(1)
        assert tape.closed.wait(1)

    def play(self, blocks: int) -> None:
        self.sound.send(Continue(9, 0))
        self._advance(blocks)

    def asked(self, stream: str, kept: bool) -> SimpleQueue[str]:
        answers = SimpleQueue[str]()
        self.sound.waveform(stream, lambda _, why: answers.put(why), kept, None)
        return answers

    def ask(self, stream: str, kept: bool = True) -> str:
        return self.asked(stream, kept).get(timeout=1)


def names_the_track(recorded: Told) -> bool:
    return any(each in str(recorded) for each in ("Nome", "fulano", "dQw4w9WgXcQ"))


def test_a_track_with_no_waveform_is_told_once_and_not_before_it_is_late(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    monkeypatch.setattr("ritmelli.audio.waveform.WAVE_CACHE", 1)
    on_air, newer = Tape(noise(2.0, 1), None), Tape(noise(0.1, 2), None)
    rig = Rig(request, monkeypatch, opener(on_air, newer), drawer())
    rig.load(0, Feed(1, STREAM, 10.0, False, False, REF), on_air)
    rig.load(1, Feed(2, STREAM, 0.0, False, False), newer)
    rig.play(199)
    assert (rig.ask(REF), recorded) == (REFUSED, [])
    rig.play(1)
    assert (rig.ask(REF), rig.ask(REF)) == (REFUSED, REFUSED)
    [told] = recorded
    about = (told["kind"], told["opens"], told["code"])
    assert about == ("health", False, "playback.no_waveform")
    assert told["numbers"] == {
        "played_seconds": 2.0,
        "streaming": True,
        "kept": 1,
        "kept_under_stream": True,
        "drawn_streams": 0,
        "drawn_files": 0,
    }
    assert not names_the_track(recorded)


def test_a_missing_waveform_comes_with_what_was_drawn_before_it(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    before, on_air = Tape(noise(0.1, 1), None), Tape(noise(2.0, 2), None)
    files = drawer(Tape(music(0.5), None), Tape(music(0.5), None))
    rig = Rig(request, monkeypatch, opener(before, on_air), files)
    rig.load(0, Feed(1, STREAM, 0.0, False, False, REF), before)
    drawn = [rig.ask(REF), rig.ask(FILE, kept=False), rig.ask(FILE, kept=False)]
    rig.load(0, Feed(2, FILE, 0.0, False, False, NEXT), on_air)
    rig.play(200)
    assert (drawn, rig.ask(NEXT)) == (["", "", ""], REFUSED)
    assert [told["numbers"] for told in recorded] == [
        {
            "played_seconds": 2.0,
            "streaming": False,
            "kept": 1,
            "kept_under_stream": False,
            "drawn_streams": 1,
            "drawn_files": 2,
        }
    ]
    assert not names_the_track(recorded)


def test_only_the_track_that_plays_can_miss_its_waveform(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    on_air, prepared = Tape(noise(2.0, 1), None), Tape(noise(0.1, 2), None)
    loaded = Tape(noise(2.0, 3), None)
    rig = Rig(request, monkeypatch, opener(on_air, prepared, loaded), drawer())
    with_an_empty_deck = rig.ask(REF)
    rig.load(0, Feed(1, STREAM, 0.0, False, False, REF), on_air)
    rig.load(1, Feed(2, FILE, 0.0, False, False, NEXT), prepared)
    rig.play(200)
    assert (with_an_empty_deck, rig.ask(REF), rig.ask(NEXT)) == (REFUSED, "", REFUSED)
    coming = Feed(3, FILE, 0.0, False, False, NEXT)
    rig.sound.feed(0, coming)
    before_the_deck_took_it = rig.ask(NEXT)
    rig.take(0, coming, loaded)
    rig.play(201)
    assert (before_the_deck_took_it, rig.ask(NEXT)) == (REFUSED, REFUSED)
    assert recorded == []


def test_a_waveform_that_fails_to_draw_is_a_fault(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    broken = drawer(KeyError(FILE), Tape(music(), ValueError(STREAM)))
    rig = Rig(request, monkeypatch, opener(), broken)
    answers = [rig.ask(FILE, kept=False), rig.ask(FILE, kept=False)]
    assert answers == [str(KeyError(FILE)), STREAM]
    faults = [(told["where"], told["fault"]["type"]) for told in recorded]
    assert faults == [("waveform", "KeyError"), ("waveform", "ValueError")]
    assert not names_the_track(recorded)


def test_a_stop_in_the_middle_of_a_drawing_is_no_fault(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    severed = Severed()
    rig = Rig(request, monkeypatch, opener(), drawer(severed))
    answers = rig.asked(FILE, kept=False)
    assert severed.reading.wait(1)
    rig.sound.stop()
    assert (answers.get(timeout=1), recorded) == ("stopped", [])
