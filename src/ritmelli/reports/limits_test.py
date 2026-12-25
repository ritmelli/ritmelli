import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.reports import limits
from ritmelli.reports.limits import Limits
from ritmelli.storage import disk

NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)


class Turns:
    def __init__(self) -> None:
        self.taken = 0
        self.held = False

    def __enter__(self) -> None:
        self.taken += 1
        self.held = True

    def __exit__(self, *_: object) -> None:
        self.held = False


def test_an_error_leaves_once_a_utc_day_and_the_next_report_says_how_often_it_came(
    tmp_path: Path,
) -> None:
    kept = Limits(tmp_path / "limits.json")
    west = timezone(timedelta(hours=-3))
    late = datetime(2026, 1, 1, 20, 59, tzinfo=west)
    first_day = [kept.take("pair.py", late, "app", 30) for _ in range(10)]
    assert first_day == [30, *[None] * 9]
    assert kept.take("pair.py", late + MINUTE, "app", 1) == 271
    assert kept.take("pair.py", late + 2 * MINUTE, "app", 1) is None
    set_back = late - DAY
    assert kept.take("pair.py", set_back, "app", 1) == 2
    assert kept.last == set_back


def test_a_day_has_five_automatic_reports_two_from_devices_and_ten_of_a_person(
    tmp_path: Path,
) -> None:
    kept = Limits(tmp_path / "limits.json")

    def left(who: limits.Who, errors: int, now: datetime) -> int:
        given = [kept.take(f"{who} {n}", now, who, 1) for n in range(errors)]
        return errors - given.count(None)

    assert left("person", 11, NOON) == 10
    assert kept.last is None
    assert (left("device", 5, NOON), left("app", 5, NOON)) == (2, 3)
    next_day = NOON + DAY
    assert (left("app", 6, next_day), left("device", 1, next_day)) == (5, 0)
    assert left("person", 11, next_day) == 10


def test_a_report_given_back_frees_its_place_and_keeps_its_count(
    tmp_path: Path,
) -> None:
    path = tmp_path / "limits.json"
    kept = Limits(path)
    for n in range(10):
        kept.take(f"said {n}", NOON, "person", 1)
    kept.give_back("said 4")
    kept.close()
    kept = Limits(path)
    assert kept.take("said 10", NOON, "person", 1) == 1
    assert kept.take("said 11", NOON, "person", 1) is None
    assert kept.take("pair.py", NOON, "app", 4) == 4
    assert kept.take("pair.py", NOON, "app", 2) is None
    kept.give_back("pair.py")
    assert kept.take("pair.py", NOON, "app", 1) == 7


def test_past_200_keys_the_oldest_with_no_report_today_leaves(tmp_path: Path) -> None:
    path = tmp_path / "limits.json"
    kept = Limits(path)
    for n in [*range(200), 5, *range(200, 205)]:
        kept.take(f"error {n}", NOON, "app", 1)
    kept.close()
    stay = [*range(6), *range(11, 205)]
    assert json.loads(path.read_bytes())["keys"].keys() == {f"error {n}" for n in stay}


def test_an_app_opened_again_holds_the_day_and_a_crooked_file_starts_from_zero(
    tmp_path: Path,
) -> None:
    path = tmp_path / "reports" / "limits.json"
    kept = Limits(path)
    kept.take("error 0", NOON, "device", 1)
    for n in range(1, 5):
        kept.take(f"error {n}", NOON, "app", 1)
    again = Limits(path)
    assert again.last == NOON
    assert again.take("error 5", NOON, "app", 1) is None
    keys = json.loads(path.read_bytes())["keys"]
    crooked: list[Json] = [[], {"keys": keys}, {"last": "noon", "keys": keys}]
    for text in ["", *map(json.dumps, crooked)]:
        path.write_text(text, encoding="utf-8")
        fresh = Limits(path)
        assert fresh.last is None
        assert fresh.take("error 0", NOON, "app", 1) == 1


def test_repeats_save_once_a_minute_and_a_close_saves_what_the_disk_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "limits.json"
    turns = Turns()
    saves: list[int] = []
    write = disk.write

    def noted(target: Path, data: Json) -> None:
        assert turns.held
        saves.append(turns.taken)
        if len(saves) > 1 and turns.taken < 305:
            raise PermissionError(target)
        write(target, data)

    monkeypatch.setattr(limits, "Lock", lambda: turns)
    monkeypatch.setattr(disk, "write", noted)
    kept = Limits(path)
    kept.close()
    for n in range(300):
        kept.take("pair.py", NOON + timedelta(milliseconds=n), "app", 1)
    for now in [NOON + MINUTE, NOON + MINUTE, NOON - MINUTE]:
        kept.take("pair.py", now, "app", 1)
    kept.give_back("pair.py")
    kept.close()
    kept.close()
    assert saves == [2, 302, 304, 306]
    assert Limits(path).take("pair.py", NOON, "app", 1) == 304
