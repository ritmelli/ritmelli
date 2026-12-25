import json
import os
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import NoReturn

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.reports.spool import Spool
from ritmelli.storage import disk

START = 1_700_000_000
IDS = [f"{99 - n}" for n in range(25)]
WINDOWS = sys.platform == "win32"


def report(name: str, **more: Json) -> dict[str, Json]:
    return {"id": name, **more}


def seeded(folder: Path, reports: list[dict[str, Json]]) -> Path:
    folder.mkdir(parents=True)
    for at, each in enumerate(reports, START):
        path = folder / f"{each['id']}.json"
        path.write_text(json.dumps(each), "utf-8")
        os.utime(path, (at, at))
    return folder


def names(spool: Spool) -> list[Json]:
    return [each["id"] for each in spool.waiting()]


def refused(*_: object, **__: object) -> NoReturn:
    raise PermissionError(13, "Permission denied")


def failed(*_: object, **__: object) -> NoReturn:
    raise OSError(5, "Input/output error")


def test_a_full_queue_lets_its_oldest_automatic_go_and_never_one_of_a_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ritmelli.reports.spool.time.time", lambda: START)
    asked = IDS[1:4]
    mixed = [report(each, by_person=each in asked) for each in IDS]
    waiting = seeded(tmp_path / "mixed" / "waiting", mixed[:15])
    spool = Spool(tmp_path / "mixed")
    assert [spool.put(each) for each in mixed[15:]] == [True] * 10
    assert names(spool) == [*asked, *IDS[8:]]
    assert max(path.stat().st_mtime for path in waiting.iterdir()) < START + 15
    of_a_person = [report(each, by_person=True) for each in IDS]
    waiting = seeded(tmp_path / "asked" / "waiting", of_a_person[:20])
    full = Spool(tmp_path / "asked")
    assert not full.put(of_a_person[20])
    assert not full.put(report("error", by_person=False))
    full.drop(IDS[0])
    monkeypatch.setattr("ritmelli.reports.spool.time.time", lambda: START + 60)
    assert full.put(of_a_person[20])
    assert names(full) == IDS[1:21]
    assert max(path.stat().st_mtime for path in waiting.iterdir()) == START + 60


def test_a_report_past_the_limit_keeps_its_last_steps_or_is_not_kept(
    tmp_path: Path,
) -> None:
    spool = Spool(tmp_path)
    steps: list[Json] = [{"ago": 12 - n, "name": "volume"} for n in range(12)]
    empty = report("whole", steps=steps, said="")
    room = 64 * 1024 - len(json.dumps(empty))
    whole = {**empty, "said": "x" * room}
    past = {**whole, "id": "past1", "said": "x" * (room + 1)}
    assert spool.put(whole) and spool.put(past)
    assert not spool.put(report("large", said="x" * 64 * 1024))
    assert spool.waiting() == [whole, {**past, "steps": steps[2:]}]


def test_the_last_ones_sent_stay_and_a_no_takes_what_waits_with_the_code(
    tmp_path: Path,
) -> None:
    sent = seeded(tmp_path / "sent", [report(each) for each in IDS[:20]])
    before = sorted(sent.iterdir())
    spool = Spool(tmp_path)
    assert spool.put(report("error", by_person=False, installation="a1"))
    assert spool.put(report("asked", by_person=True, installation="a1"))
    assert spool.put(report("alone", by_person=True, installation=None))
    spool.clear()
    spool.sent("error", START + 60)
    assert (names(spool), sorted(sent.iterdir())) == (["alone"], before)
    spool.sent("alone", START - 60.5)
    left = {path.stem: path.stat().st_mtime for path in sent.iterdir()}
    assert left == {**{IDS[n]: START + n for n in range(1, 20)}, "alone": START - 60.5}


def test_a_disk_that_refuses_raises_nothing_and_only_a_torn_file_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = [report(each) for each in IDS[:20]]
    torn = seeded(tmp_path / "waiting", full) / "torn.json"
    torn.write_bytes(b'{"id": "torn"')
    spool = Spool(tmp_path)
    for name in ("read_bytes", "stat"):
        with monkeypatch.context() as held:
            held.setattr(Path, name, failed)
            assert spool.waiting() == []
    assert (spool.waiting(), torn.exists()) == (full, False)
    monkeypatch.setattr(disk, "write_bytes", failed)
    assert (spool.put(report("error")), spool.waiting()) == (False, full)
    for each in IDS[:2]:
        spool.sent(each, START)
    monkeypatch.setattr(Path, "replace", refused)
    spool.sent(IDS[2], START)
    assert spool.waiting() == full[3:]
    assert {path.stem for path in (tmp_path / "sent").iterdir()} == {*IDS[:2]}


def test_a_report_another_program_holds_open_does_not_go_out_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spool = Spool(tmp_path)
    assert spool.put(report("held"))
    path = tmp_path / "waiting" / "held.json"
    with path.open("rb"), monkeypatch.context() as other:
        if not WINDOWS:
            other.setattr(Path, "replace", refused)
            other.setattr(Path, "unlink", refused)
        spool.sent("held", START)
        assert (spool.waiting(), path.exists()) == ([], True)
    assert (spool.waiting(), path.exists()) == ([], False)
    copy = tmp_path / "sent" / "held.json"
    assert json.loads(copy.read_bytes()) == report("held")
    assert copy.stat().st_mtime == START


class Turn:
    held = False

    def __enter__(self) -> None:
        self.held = True

    def __exit__(self, *_: object) -> None:
        self.held = False


def test_each_call_reads_and_changes_the_folder_only_in_its_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn, seen = Turn(), list[bool]()
    for folder in ("waiting", "sent"):
        seeded(tmp_path / folder, [report(n, installation="a1") for n in IDS[:20]])

    def watched(real: Callable[..., object]) -> Callable[..., object]:
        def call(path: Path, *args: object) -> object:
            seen.append(turn.held)
            return real(path, *args)

        return call

    monkeypatch.setattr("ritmelli.reports.spool.Lock", lambda: turn)
    for name in ("glob", "replace", "unlink"):
        monkeypatch.setattr(Path, name, watched(getattr(Path, name)))
    monkeypatch.setattr(os, "utime", watched(os.utime))
    monkeypatch.setattr(disk, "write_bytes", watched(disk.write_bytes))
    spool = Spool(tmp_path)
    put, sent = partial(spool.put, report("one")), partial(spool.sent, "one", START)
    for call in (put, spool.waiting, sent, partial(spool.drop, "one"), spool.clear):
        seen.clear()
        call()
        assert seen and all(seen)
