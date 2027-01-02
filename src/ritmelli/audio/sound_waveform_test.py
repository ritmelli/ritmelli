import math
from collections.abc import Callable
from pathlib import Path
from queue import SimpleQueue
from typing import Any, override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.a_to_b_test import manual_playback, started
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.feeder import Decoder, Feed, OpenDecoder
from ritmelli.audio.feeder_test import Frozen, Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import AudioCommand, Continue, Hold, Load
from ritmelli.audio.sound import Metered, Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.audio.transition.planner import VOLUME, Planned
from ritmelli.audio.waveform_test import noise

type Told = list[dict[str, Any]]

REF = "youtube:dQw4w9WgXcQ"
NEXT = "youtube:abcdefghijk"
PICKED = "youtube:lmnopqrstuv"
STREAM = "https://youtu.be/dQw4w9WgXcQ"
FILE = r"C:\Users\fulano\Music\Nome Secreto.m4a"
REFUSED = "no waveform of the stream was kept"


class Severed(Frozen):
    @override
    def read(self, frames: int) -> NDArray[np.float32] | None:
        if not self.reading.is_set():
            self.reading.set()
            return music(0.5)
        super().read(frames)
        raise ValueError(STREAM)


class Rig:
    def __init__(
        self,
        request: pytest.FixtureRequest,
        monkeypatch: pytest.MonkeyPatch,
        fed: OpenDecoder,
        drawn: Callable[[str], Decoder],
    ) -> None:
        self._monkeypatch = monkeypatch
        self._advance = manual_playback(monkeypatch)
        self.sound = Sound(
            lambda: None, no_dll, fed, drawn, 12000, Realtime(), Heard(), None, None
        )
        self.sound.start()
        request.addfinalizer(self.sound.stop)

    def load(self, deck: int, feed: Feed, tape: Tape) -> None:
        load = Load(feed.generation, deck, feed.generation, feed.seconds)
        self._bring(deck, feed, tape, load)

    def hand_over(self, feed: Feed, tape: Tape) -> None:
        at_once = Planned(0, 1, 0, feed.seconds, 0.0, VOLUME, 0.0)
        start = started(at_once, feed.generation)
        self._bring(1, feed, tape, Continue(9, 0), start)

    def _bring(
        self, deck: int, feed: Feed, tape: Tape, *commands: AudioCommand
    ) -> None:
        self.sound.feed(deck, feed)
        for command in (*commands, Hold(8, deck)):
            self.sound.send(command)
        self._advance(1)
        assert tape.closed.wait(1)

    def play(self, blocks: int) -> None:
        self.sound.send(Continue(9, 0))
        self._advance(blocks)

    def asked(self, stream: str, kept: bool) -> SimpleQueue[str]:
        answers = SimpleQueue[str]()
        self.sound.waveform(stream, lambda _, why: answers.put(why), kept, math.inf)
        return answers

    def ask(self, stream: str, kept: bool = True) -> str:
        return self.asked(stream, kept).get(timeout=1)

    def ask_as_it_loads(self, stream: str, load: Load, first: bool) -> str:
        loads = [load]

        def land(now: bool) -> None:
            if now and loads:
                self.sound.send(loads.pop())
                self._advance(1)

        def seconds(mixer: Metered) -> float:
            land(first)
            position = Mixer.seconds.__get__(mixer)
            land(not first)
            return position

        with self._monkeypatch.context() as patched:
            patched.setattr(Metered, "seconds", property(seconds))
            return self.ask(stream)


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
    assert about == ("health", True, "playback.no_waveform")
    assert told["numbers"] == {
        "played_seconds": 2.0,
        "streaming": True,
        "kept": 1,
        "kept_under_stream": True,
        "drawn_streams": 0,
        "drawn_files": 0,
    }
    assert not names_the_track(recorded)


def test_a_track_a_transition_brought_in_is_told_with_what_was_drawn_before_it(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    recorded: Told,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("ritmelli.audio.sound.WAVE_LATE_S", 1.0)
    before, on_air = Tape(noise(0.1, 1), None), Tape(noise(1.0, 2), None)
    held, slow, file = Frozen(), Frozen(), str(tmp_path / "Nome Secreto.m4a")
    Path(file).touch()
    files = drawer(Tape(noise(0.1, 3), None), slow)
    rig = Rig(request, monkeypatch, opener(before, held, on_air), files)
    rig.load(0, Feed(1, STREAM, 0.0, False, False, REF), before)
    rig.sound.feed(1, Feed(2, FILE, 0.0, False, False, PICKED, keep_waveform=True))
    assert held.reading.wait(1)
    drawn = [rig.ask(REF), rig.ask(PICKED)]
    asks = [rig.asked(file, kept=False)]
    assert slow.reading.wait(1)
    asks += [rig.asked(file, kept=False) for _ in range(2)]
    slow.close()
    drawn += [answers.get(timeout=1) for answers in asks]
    drawn += [rig.ask(file, kept=False), rig.ask(file, kept=True)]
    rig.hand_over(Feed(3, file, 0.0, False, False, NEXT), on_air)
    rig.play(100)
    assert [*drawn, rig.ask(NEXT)] == [*[""] * 6, REFUSED, REFUSED]
    assert [told["opens"] for told in recorded] == [True]
    assert [told["numbers"] for told in recorded] == [
        {
            "played_seconds": 1.0,
            "streaming": False,
            "kept": 2,
            "kept_under_stream": False,
            "drawn_streams": 1,
            "drawn_files": 5,
        }
    ]
    assert not names_the_track(recorded)


def test_only_the_track_that_plays_can_miss_its_waveform(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    monkeypatch.setattr("ritmelli.audio.sound.WAVE_LATE_S", 1.0)
    on_air, prepared = Tape(noise(1.0, 1), None), Tape(noise(0.1, 2), None)
    begun, ending = Tape(noise(0.1, 3), None), Tape(noise(1.0, 4), None)
    tapes = opener(on_air, prepared, begun, ending)
    rig = Rig(request, monkeypatch, tapes, drawer())
    with_an_empty_deck = rig.ask(REF)
    rig.load(0, Feed(1, STREAM, 0.0, False, False, REF), on_air)
    rig.load(1, Feed(2, FILE, 0.0, False, False, NEXT), prepared)
    rig.play(100)
    assert (with_an_empty_deck, rig.ask(REF), rig.ask(NEXT)) == (REFUSED, "", REFUSED)
    rig.sound.feed(0, Feed(3, FILE, 0.0, False, False, NEXT))
    assert begun.reading.wait(1)
    as_it_loads = rig.ask_as_it_loads(NEXT, Load(3, 0, 3, 0.0), first=False)
    as_it_leaves = rig.ask_as_it_loads(NEXT, Load(4, 0, 4, 60.0), first=True)
    rig.load(0, Feed(5, FILE, 0.0, False, False, NEXT), ending)
    rig.play(101)
    assert (as_it_loads, as_it_leaves, rig.ask(NEXT)) == (REFUSED, REFUSED, REFUSED)
    assert recorded == []


def test_a_waveform_that_fails_to_draw_is_a_fault_and_fails_each_of_its_asks(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    severed = Severed()
    rig = Rig(request, monkeypatch, opener(), drawer(KeyError(FILE), severed))
    assert rig.ask(FILE, kept=False) == str(KeyError(FILE))
    pages = [rig.asked(FILE, kept=False)]
    assert severed.reading.wait(1)
    pages.append(rig.asked(FILE, kept=False))
    severed.close()
    assert [page.get(timeout=1) for page in pages] == [STREAM] * 2
    faults = [(told["where"], told["fault"]["type"]) for told in recorded]
    assert faults == [("waveform", "KeyError"), ("waveform", "ValueError")]
    assert not names_the_track(recorded)


def test_a_stop_in_the_middle_of_a_drawing_answers_each_ask_once_and_is_no_fault(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    severed = Severed()
    rig = Rig(request, monkeypatch, opener(), drawer(severed))
    first = rig.asked(FILE, kept=False)
    assert severed.reading.wait(1)
    pages = [first, rig.asked(FILE, kept=False)]
    rig.sound.stop()
    assert [page.get(timeout=1) for page in pages] == ["stopped"] * 2
    assert ([page.empty() for page in pages], recorded) == ([True, True], [])


def test_an_ask_made_as_the_one_before_is_answered_gets_its_own_answer(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    tapes, answers = [Tape(music(0.5), None) for _ in range(3)], SimpleQueue[str]()
    rig = Rig(request, monkeypatch, opener(), drawer(*tapes))

    def again(_: object, why: str) -> None:
        answers.put(why)
        rig.sound.waveform(FILE, lambda _, why: answers.put(why), False, math.inf)

    told = list[str]()
    for until in (0.0, math.inf):
        rig.sound.waveform(FILE, again, False, until)
        told += [answers.get(timeout=1) for _ in range(2)]
    assert told == ["timeout", "", "", ""]
    assert all(tape.closed.is_set() for tape in tapes)
