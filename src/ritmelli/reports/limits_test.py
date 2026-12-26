import json
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.reports import limits
from ritmelli.reports.limits import Limits
from ritmelli.storage import disk

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)


@pytest.fixture(autouse=True)
def no_wait_for_the_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    def returned_at_once(_descriptor: int) -> None:
        pass

    monkeypatch.setattr(os, "fsync", returned_at_once)


def test_an_error_leaves_once_a_utc_day_and_the_next_report_says_how_often_it_came(
    tmp_path: Path,
) -> None:
    path = tmp_path / "limits.json"
    kept = Limits(path)
    west = timezone(timedelta(hours=-3))
    late = datetime(2026, 1, 1, 20, 59, tzinfo=west)
    ahead = late + 1000 * DAY
    for now in (ahead, ahead + DAY):
        assert kept.take("pair.py", now, "app", 1) == 1
    first_day = [kept.take("pair.py", late, "app", 30) for _ in range(10)]
    assert first_day == [30, *[None] * 9]
    assert kept.take("pair.py", late + MINUTE, "app", 1) == 271
    for now in (late, late + MINUTE):
        assert kept.take("pair.py", now, "app", 1) is None
    errors = [f"error {n}" for n in range(int(limits.AUTOMATIC))]
    for days, on_the_day_before in ((2, 1), (3, None)):
        set_back = late + days * DAY
        midnight = set_back + MINUTE
        assert None not in [kept.take(each, midnight, "app", 1) for each in errors]
        assert kept.take("error 0", set_back, "app", 1) == on_the_day_before
        assert kept.last == set_back
        kept = Limits(path)
        for each in ("error 0", "one more"):
            assert kept.take(each, midnight + MINUTE, "app", 1) is None
    assert kept.take("pair.py", ahead, "app", 1) == 3


def test_a_day_caps_automatic_reports_those_of_devices_and_those_of_a_person_apart(
    tmp_path: Path,
) -> None:
    kept = Limits(tmp_path / "limits.json")

    def left(who: limits.Who, errors: int, now: datetime) -> int:
        kind = "said" if who == "person" else "error"
        given = [kept.take(f"{kind} {n}", now, who, 1) for n in range(errors)]
        return errors - given.count(None)

    assert left("person", 11, NOON) == 10
    assert kept.last is None
    assert (left("device", 5, NOON), left("app", 5, NOON)) == (2, 3)
    next_day = NOON + DAY
    parts = [left("app", 2, next_day), left("device", 5, next_day)]
    assert [*parts, left("app", 9, next_day)] == [2, 2, 1]


def test_a_report_given_back_frees_its_place_and_keeps_its_count(
    tmp_path: Path,
) -> None:
    path = tmp_path / "limits.json"
    kept = Limits(path)
    for n in range(int(limits.BY_PERSON)):
        kept.take(f"said {n}", NOON, "person", 1)
    kept.give_back("said 0")
    kept.close()
    kept = Limits(path)
    assert kept.take("said again", NOON, "person", 1) == 1
    assert kept.take("said once more", NOON, "person", 1) is None
    next_day = NOON + DAY
    assert kept.take("pair.py", next_day, "app", 30) == 30
    assert kept.take("pair.py", NOON, "app", 4) == 4
    kept.give_back("pair.py")
    assert kept.take("pair.py", next_day, "app", 1) is None
    assert kept.take("pair.py", NOON, "app", 1) == 6


def test_past_the_most_keys_the_oldest_with_no_report_near_today_leaves(
    tmp_path: Path,
) -> None:
    path = tmp_path / "limits.json"
    kept = Limits(path)
    for n, days in enumerate((-2, -1, 1)):
        kept.take(f"error {n}", NOON + days * DAY, "app", 1)
    for n in [*range(3, 200), 8, *range(200, 205)]:
        kept.take(f"error {n}", NOON, "app", 1)
    kept.close()
    stay = [*range(1, 9), *range(13, 205)]
    assert json.loads(path.read_bytes())["keys"].keys() == {f"error {n}" for n in stay}


def test_an_app_opened_again_holds_the_day_and_a_crooked_file_starts_from_zero(
    tmp_path: Path,
) -> None:
    path = tmp_path / "reports" / "limits.json"
    kept = Limits(path)
    kept.take("error 0", NOON, "device", 1)
    for n in range(1, int(limits.AUTOMATIC)):
        kept.take(f"error {n}", NOON, "app", 1)
    again = Limits(path)
    assert again.last == NOON
    later = NOON + MINUTE
    assert again.take("one more", later, "app", 1) is None
    assert again.last == later
    keys = json.loads(path.read_bytes())["keys"]
    crooked: list[Json] = [{"keys": keys}, {"last": "noon", "keys": keys}]
    for text in ["", *map(json.dumps, crooked)]:
        path.write_text(text, encoding="utf-8")
        fresh = Limits(path)
        assert fresh.last is None
        assert fresh.take("error 0", NOON, "app", 1) == 1


def test_repeats_wait_to_save_and_a_close_saves_what_the_disk_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "limits.json"
    turns = MagicMock()
    saves: list[int] = []
    write = disk.write

    def noted(target: Path, data: Json) -> None:
        taken = turns.__enter__.call_count
        assert taken > turns.__exit__.call_count
        saves.append(taken)
        if 2 < taken < 305:
            raise PermissionError(target)
        write(target, data)

    monkeypatch.setattr(limits, "Lock", lambda: turns)
    monkeypatch.setattr(disk, "write", noted)
    kept = Limits(path)
    kept.close()
    for n in range(300):
        kept.take("pair.py", NOON + timedelta(seconds=n / 5), "app", 1)
    for now in [NOON + MINUTE, NOON + MINUTE, NOON - MINUTE]:
        kept.take("pair.py", now, "app", 1)
    kept.close()
    kept.close()
    kept.give_back("pair.py")
    kept.close()
    assert saves == [2, 302, 304, 305, 308]
    assert Limits(path).take("pair.py", NOON, "app", 1) == 304
