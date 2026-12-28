import importlib
import io
import json
import os
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import IO, Any, override

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath import start, updater_silent
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.aftermath.updater import MOST_BYTES
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.update import run_state

DAY = 86400.0
RAN = datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp()
THIRD_DAY = RAN + 3 * DAY


@pytest.fixture(autouse=True)
def moved() -> Iterator[Callable[[str], None]]:
    """The PC is 2 hours behind UTC, and 3 once its summer time ends, between RAN and
    THIRD_DAY, until it moves to another time zone. Windows has no tzset, so there it
    stays in its own."""
    tzset = getattr(time, "tzset", None)
    with pytest.MonkeyPatch.context() as patch:

        def move(zone: str) -> None:
            if tzset:
                patch.setenv("TZ", zone)
                tzset()

        move("BRT3BRST,J300,J356")
        yield move
    if tzset:
        tzset()


def left(ran: float) -> bytes:
    """The state after a round at that time."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ran))
    return json.dumps({"estado": "parado", "quando": stamp}).encode()


def turns(first: float, count: int) -> list[float]:
    """The times of the reads of an app that stays open on a PC that stays awake."""
    return [first + turn * start.EVERY_S for turn in range(count)]


def told_in(
    app: Path, recorded: Told, times: list[float], *states: bytes | None
) -> list[object]:
    """The app opens in a process of its own, reads each state at its time, the last one
    in the times left, and closes. Gives the days of each stop it told, and the place of
    each error."""
    recorded.clear()
    importlib.reload(updater_silent)
    each = [*states, *states[-1:] * (len(times) - len(states))]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "fsync", bool)
        patch.setattr(updater_silent, "clock", partial(next, iter(times)))
        opened(app, *each)
    return [told.get("where") or told["numbers"]["days"] for told in recorded]


def test_old_reads_in_a_row_are_told_and_a_round_in_the_middle_starts_again(
    tmp_path: Path, recorded: Told
) -> None:
    told, old = partial(told_in, tmp_path, recorded), left(RAN)
    assert told(turns(THIRD_DAY, 3), old) == []
    assert told(turns(THIRD_DAY, 8), *[old] * 3, left(THIRD_DAY + 1500)) == []
    for other in (left(RAN - 1), left(RAN + 1)):
        assert told(turns(THIRD_DAY, 6), *[old] * 3, other) == []
    assert told(turns(RAN + 2 * DAY, 4), old) == []
    assert told(turns(RAN + 2 * DAY, 5), old) == [2]
    assert told(turns(THIRD_DAY, 4), old) == [3]


def test_a_stop_is_told_once_for_each_day_it_lasts_also_when_the_app_opens_again(
    tmp_path: Path, recorded: Told, moved: Callable[[str], None]
) -> None:
    told, old = partial(told_in, tmp_path, recorded), left(RAN)
    third = turns(THIRD_DAY - 5 * start.EVERY_S, 6)
    assert told([*third, RAN + DAY, *third], old) == [2, 3]
    assert told(turns(THIRD_DAY + DAY / 2, 6), None, old) == []
    moved("HST10")
    assert told(turns(THIRD_DAY + 3600, 6), old) == []
    assert told(turns(THIRD_DAY + 1.5 * DAY, 6), old) == [4]
    assert told(turns(THIRD_DAY + 5 * DAY, 6), left(THIRD_DAY + DAY)) == [4]
    shorter = left(THIRD_DAY + 5 * DAY)
    eighth = THIRD_DAY + 8 * DAY
    apart = [
        *turns(eighth, 3),
        *turns(eighth + 7200, 3),
        *turns(eighth + 3600, 3),
        THIRD_DAY + 6 * DAY,
        *turns(eighth + 5400, 3),
    ]
    assert told(apart, shorter) == []
    assert told(turns(eighth, 4), shorter) == [3]
    assert told(turns(THIRD_DAY + 9 * DAY, 3), shorter) == []
    assert told(turns(THIRD_DAY + 9 * DAY, 4), shorter) == [4]


def test_an_app_that_opens_again_and_again_with_an_old_read_in_each_tells_nothing(
    tmp_path: Path, recorded: Told
) -> None:
    told = partial(told_in, tmp_path, recorded)
    for at in turns(THIRD_DAY, 4):
        assert told([at], left(RAN)) == []


def test_old_reads_from_before_and_after_a_sleep_or_a_clock_set_back_do_not_add_up(
    tmp_path: Path, recorded: Told
) -> None:
    told, awake = partial(told_in, tmp_path, recorded), turns(THIRD_DAY, 3)
    back = [*awake, RAN + DAY, *turns(awake[-1] + start.EVERY_S, 3)]
    for between in (left(RAN), None):
        assert told(back, *[left(RAN)] * 3, between, left(RAN)) == []
    wakes = [THIRD_DAY + wake * 7200 for wake in range(9)]
    assert told(wakes, left(RAN)) == []
    for after in (721.0, 0.0, -3600.0):
        assert told([*awake, *turns(awake[-1] + after, 3)], left(RAN)) == []
    assert told([*awake, *turns(awake[-1] + 8 * 3600, 4)], left(RAN)) == [3]
    slow = [THIRD_DAY + DAY + turn * 720 for turn in range(4)]
    assert told(slow, left(RAN)) == [4]


def test_a_state_with_no_time_or_a_wrong_one_tells_no_stop_and_breaks_no_read(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, four = partial(told_in, tmp_path, recorded), turns(THIRD_DAY, 4)
    wrong = [20261220, "2026-13-20T12:00:00", "0001-01-01T00:00:00"]
    states = [json.dumps({"quando": each}).encode() for each in wrong]
    for state in (None, b"{}", *states, left(THIRD_DAY + 5 * DAY)):
        assert told(four, state) == []
    full = left(RAN) + b" " * (MOST_BYTES - len(left(RAN)))
    assert told(four, full + b" ") == ["aftermath.updater"]
    assert told(four, full) == [3]
    opens, loads, asked = Path.open, json.loads, list[object]()

    class Swapped(io.BytesIO):
        """What the update task swaps the state for right before the file opens."""

        @override
        def read(self, size: int | None = -1, /) -> bytes:
            asked.append(size)
            return super().read(size)

    def swapped(path: Path, mode: str = "r", *rest: Any, **options: Any) -> IO[Any]:
        if path.name == run_state.NAME and "r" in mode:
            asked.append(mode)
            files.append(Swapped(full + b" " * (len(files) < 4)))
            return files[-1]
        return opens(path, mode, *rest, **options)

    def decoded(text: str | bytes) -> object:
        assert all(file.closed for file in files)
        return loads(text)

    files = list[Swapped]()
    monkeypatch.delitem(start.readers, "updater")
    monkeypatch.setattr(Path, "open", swapped)
    monkeypatch.setattr(json, "loads", decoded)
    for days in ([], [4]):
        assert told(turns(THIRD_DAY + DAY, 4), left(RAN)) == days
    assert asked == ["rb", MOST_BYTES + 1] * 8


def test_only_the_days_leave_the_state_that_a_round_wrote(
    tmp_path: Path, recorded: Told
) -> None:
    secrets = {"nova": {"notas": SECRETS}, "log": " ".join(SECRETS)}
    run_state.write(tmp_path, {"estado": "parado", "erro": secrets, **secrets})
    state = (tmp_path / run_state.NAME).read_bytes()
    told_in(tmp_path, recorded, turns(time.time() + 3.5 * DAY, 4), state)
    recorded = [each for each in recorded if each.get("code") == "updater.silent"]
    [told] = [{**each, "at": "", "up": 0} for each in recorded]
    about = {"process": "app", "kind": "reason", "opens": False}
    days = {"code": "updater.silent", "numbers": {"days": 3}}
    assert json.dumps(told) == json.dumps({"at": "", "up": 0, **about, **days})
    kept = (tmp_path / "data/logs/aftermath.json").read_text("utf-8")
    assert not [secret for secret in SECRETS if secret in kept]
