import io
import json
import sys
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from ritmelli.audio.voice_changer.converter import Converter, Models, Reference
from ritmelli.audio.voice_changer.converter_test import reference_and_models
from ritmelli.audio.voice_changer.speaker_pitch import PitchMeasure
from ritmelli.ports.onnx.session import NotOnTheCard
from ritmelli.ports.voice_changer import child
from ritmelli.ports.voice_changer.child_serve_test import (
    LAYOUT,
    Captured,
    ring_in_memory,
)
from ritmelli.reports.allowlist_test import SECRETS

SERVED = 7
Told = list[dict[str, Any]]


class Bench:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 0.0
        self.journal: list[object] = []
        self.stopped = Event()
        journal = self.journal
        opened = (ring_in_memory()[0], lambda: journal.append("closed"))
        self.wiring = child.Wiring(lambda: opened, self.load, NotOnTheCard)
        monkeypatch.setattr(child, "monotonic", lambda: self.now)
        monkeypatch.setattr(child, "sleep", self.sleep)
        monkeypatch.setattr(child, "high_priority", lambda: journal.append("priority"))
        monkeypatch.setattr(child, "trim_memory", lambda: journal.append("trim"))
        monkeypatch.setattr(child, "serve", self.serve)

    def sleep(self, seconds: float) -> None:
        self.journal.append(seconds)
        self.now += seconds

    def load(self) -> tuple[Reference, Models]:
        self.journal.append("load")
        return reference_and_models()

    def serve(self, _: object, changer: Converter, measure: object, __: object) -> int:
        self.journal.append((changer.semitone_shift, type(measure)))
        return SERVED

    def start(self, speaker_hz: float | None) -> int:
        return child.start(220.0, speaker_hz, self.stopped, self.wiring)


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> Bench:
    return Bench(monkeypatch)


def test_a_speaker_pitch_shifts_and_none_measures_after_load_and_trim(
    bench: Bench,
) -> None:
    assert (bench.start(110.0), bench.start(None)) == (SERVED, SERVED)
    steps = ["priority", "load", "trim"]
    shifts = [(12.0, type(None)), (0.0, PitchMeasure)]
    assert bench.journal == [*steps, shifts[0], *steps, shifts[1]]


def test_a_model_off_the_card_says_error_card_and_is_not_worth_a_report(
    bench: Bench, capfd: Captured, recorded: Told
) -> None:
    def off_the_card() -> tuple[Reference, Models]:
        raise NotOnTheCard("modelo é")

    bench.wiring = bench.wiring._replace(load=off_the_card)
    assert bench.start(110.0) == 2
    said = "error card NotOnTheCard: modelo \\xe9\n"
    assert (capfd.readouterr().out, bench.journal) == (said, ["priority", "closed"])
    assert [told["opens"] for told in recorded] == [False]


def test_a_load_that_fails_says_error_engine_and_tells_its_line_and_no_text(
    bench: Bench, capfd: Captured, recorded: Told
) -> None:
    text = " ".join(SECRETS)

    def fails() -> tuple[Reference, Models]:
        raise FileNotFoundError(text)

    bench.wiring = bench.wiring._replace(load=fails)
    assert bench.start(110.0) == 2
    said = f"error engine FileNotFoundError: {text}\n"
    assert (capfd.readouterr().out, bench.journal) == (said, ["priority", "closed"])
    [told] = recorded
    assert (told["where"], told["opens"]) == ("load", True)
    assert told["fault"]["type"] == "FileNotFoundError"
    file = "ports/voice_changer/child_start_test.py"
    line = fails.__code__.co_firstlineno + 1
    last = {"file": file, "function": "fails", "line": line, "ours": True}
    assert told["fault"]["frames"][-1] == last
    assert not [secret for secret in SECRETS if secret in str(told)]


def test_an_input_ended_in_the_load_exits_with_0_and_no_serve(bench: Bench) -> None:
    def ended_meanwhile() -> tuple[Reference, Models]:
        bench.stopped.set()
        return bench.load()

    bench.wiring = bench.wiring._replace(load=ended_meanwhile)
    assert (bench.start(110.0), bench.journal) == (0, ["priority", "load", "closed"])


def test_no_ring_in_10_s_says_error_filter(bench: Bench, capfd: Captured) -> None:
    bench.wiring = bench.wiring._replace(open_ring=lambda: None)
    assert bench.start(110.0) == 3
    said = "error filter no microphone with the filter in use\n"
    assert (capfd.readouterr().out, bench.journal) == (said, [0.25] * 40)


def test_main_hears_its_input_from_before_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "voz.json").write_text('{"tom_hz": 220}', "utf-8")
    asked = {"voice_engine": "", "voice": str(tmp_path), "speaker_hz": 110.0}
    heard: list[object] = []

    def start(tom_hz: float, speaker_hz: float, stopped: Event, _: object) -> int:
        heard.extend((tom_hz, speaker_hz, stopped.wait(1)))
        return SERVED

    monkeypatch.setattr(sys, "stdin", io.StringIO("stop\n"))
    monkeypatch.setattr(child, "start", start)
    assert child.main([json.dumps({**asked, "layout": str(LAYOUT)})]) == SERVED
    assert heard == [220.0, 110.0, True]
