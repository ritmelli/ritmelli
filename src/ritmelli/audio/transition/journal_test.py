from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

import pytest

from ritmelli.audio.core.deck_test import block
from ritmelli.audio.transition.journal import line, portrait, write
from ritmelli.audio.transition.planner import VOLUME, Planned
from ritmelli.audio.transition.planner_test import kept, track, volume

NOON = datetime.fromisoformat("2025-06-15 12:00").timestamp()
DAY = 24 * 3600.0


def test_a_line_holds_the_plan_the_file_end_portrait_of_a_and_the_margin_left() -> None:
    out = kept(60.0, 50, track((45, 0.25), (5, 0.0)))
    plan, refused = volume(60.75, 0.0, 0.25), replace(VOLUME, reason="short_start")
    said = line(out, Planned(75, 45, 25, 0.25, 0.0, plan, 61.0), 0.125, 60.5)
    ended = {
        "file_end": 61.0,
        "portrait": [-12.0, -12.0, -12.0, -12.0, -15.1],
        "volume_at": pytest.approx(60.7),
        "volume_ahead": pytest.approx(0.2),
    }
    assert said == {"plan": asdict(plan), **ended, "took": 0.125, "ahead": 0.25}
    assert line(out, refused, 0.5, 60.5) == {
        "plan": asdict(refused),
        **ended,
        "took": 0.5,
        "ahead": None,
    }


def test_a_late_volume_plan_keeps_its_planned_handover_and_how_late_it_came() -> None:
    out = kept(60.0, 50, track((45, 0.25), (100, 0.0)))
    moved = Planned(95, 95, 25, 0.25, 0.0, volume(60.95, 0.0, 0.25), 61.95)
    said = line(out, moved, 0.125, 60.8)
    assert (said["ahead"], said["volume_at"], said["volume_ahead"]) == pytest.approx(
        (0.15, 60.7, -0.1)
    )
    silent = kept(60.0, 50, track((50, 0.0)))
    no_end = line(silent, replace(VOLUME, reason="no_end"), 0.5, 60.8)
    assert (no_end["volume_at"], no_end["volume_ahead"]) == (None, None)


def test_the_portrait_is_the_level_of_each_tenth_back_from_the_end_of_a() -> None:
    blocks = [block(1.0), *track((10, 0.1), (9, 0.0), (1, 0.5), (10, 0.0))]
    assert portrait(kept(0.0, 0, blocks)) == [0.0, -20.0, -16.0, -120.0]


def test_each_line_goes_to_the_file_of_its_day_with_its_time(tmp_path: Path) -> None:
    folder = tmp_path / "logs" / "passagens"
    write(folder, NOON, {"plan": 1})
    write(folder, NOON + 60, {"plan": 2})
    write(folder, NOON + DAY, {"plan": 3})
    days = {day.name: day.read_text("utf-8") for day in folder.iterdir()}
    assert days == {
        "2025-06-15.jsonl": f'{{"time": {NOON}, "plan": 1}}\n'
        f'{{"time": {NOON + 60}, "plan": 2}}\n',
        "2025-06-16.jsonl": f'{{"time": {NOON + DAY}, "plan": 3}}\n',
    }


def test_a_file_more_than_seven_days_old_goes_at_the_next_line_or_stays_if_it_cannot(
    tmp_path: Path,
) -> None:
    (tmp_path / "2025-06-06.jsonl").mkdir()
    for name in ("2025-06-07.jsonl", "2025-06-08.jsonl"):
        (tmp_path / name).write_text("{}\n", "utf-8")
    write(tmp_path, NOON, {})
    assert sorted(day.name for day in tmp_path.iterdir()) == [
        "2025-06-06.jsonl",
        "2025-06-08.jsonl",
        "2025-06-15.jsonl",
    ]
