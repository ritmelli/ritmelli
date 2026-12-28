import json
import time
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import messages
from ritmelli.audio.a_to_b_test import Told, next_track
from ritmelli.audio.device import Memory
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Realtime, drawer, reading
from ritmelli.audio.transition.planner import VOLUME, Planned


def nan_near_the_end() -> NDArray[np.float32]:
    audio = music(*[0.25] * 400)
    audio[-2 * messages.BLOCK] = np.nan
    return audio


def planned(text: str, journal: Path, *on_air: NDArray[np.float32]) -> Told:
    told, answers = Told(), Told()
    tracks = (audio for a in on_air for audio in (a, music(*[0.25] * 100)))
    tapes = opener(*(Tape(audio, None) for audio in tracks))
    ring = reading(text, messages.BLOCK)[0]
    sound = Sound(ring, no_dll, tapes, drawer(), 12000, Realtime(), told, None, journal)
    sound.use(Memory(), 0)
    sound.start()
    try:
        for each in range(len(on_air)):
            sound.feed(0, Feed(2 * each + 1, "a.webm", 60.0, False, False))
            sound.send(messages.Load(2 * each + 1, 0, 2 * each + 1, 60.0))
            sound.send(messages.Hold(2 * each + 2, 0))
            told.wait(messages.Held, each + 1)
            feed = next_track(2 * each + 2, "b.webm")
            sound.prepare(feed, (None, None), answers, None)
            answers.wait(object, each + 1)
    finally:
        sound.stop()
    told.extend(answers)
    return told


def test_after_a_plan_its_line_reaches_the_file_of_the_day(
    text: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    journal, began = tmp_path / "logs" / "passagens", time.time()
    told = planned(text, journal, nan_near_the_end(), music(*[0.25] * 400))
    held, [answer] = told.of(messages.Held)[-1], told.of(Planned)
    [day] = journal.iterdir()
    said = json.loads(day.read_text("utf-8"))
    assert began <= said.pop("time") <= time.time() and 0 < said.pop("took") < 1
    assert said == {
        "plan": asdict(answer.plan),
        "file_end": 64.0,
        "portrait": [-12.0] * 40,
        "ahead": answer.plan.at - held.seconds,
        "volume_at": pytest.approx(63.75),
        "volume_ahead": pytest.approx(63.75 - held.seconds),
    }
    assert told.of(Plan) == [replace(VOLUME, reason="failed")]
    assert capsys.readouterr().err.count("Traceback") == 2


def test_a_journal_that_cannot_be_written_says_so_once_and_the_plans_go_on(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    taken = tmp_path / "passagens-ç"
    taken.write_text("", "utf-8")
    two = (music(*[0.25] * 400) for _ in range(2))
    assert len(planned(text, taken, *two).of(Planned)) == 2
    said = capsys.readouterr().err
    assert said.startswith("the journal of transitions failed: ")
    assert said.count("\n") == 1 and said.endswith("passagens-\\xe7'\"\n")
