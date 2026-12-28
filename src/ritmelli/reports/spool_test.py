import json
import os
import sys
import time
from collections.abc import Callable
from functools import partial
from itertools import pairwise
from pathlib import Path
from threading import Lock
from unittest.mock import Mock

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.reports.spool import Spool, in_the_order_they_left
from ritmelli.storage import disk

START = 1_700_000_000
IDS = [f"{99 - n}" for n in range(25)]
WINDOWS = sys.platform == "win32"
refused = Mock(side_effect=PermissionError(13, "Permission denied"))
failed = Mock(side_effect=OSError(5, "Input/output error"))


def report(name: str, **more: Json) -> dict[str, Json]:
    return {"id": name, **more}


def seeded(folder: Path, reports: list[dict[str, Json]], first: int = 0) -> Path:
    folder.mkdir(parents=True)
    for n, each in enumerate(reports):
        number = f"{first + n}-" if first else ""
        path = folder / f"{number}{each['id']}.json"
        path.write_text(json.dumps(each), "utf-8")
        os.utime(path, (START + n, START + n))
    return folder


def names(spool: Spool) -> list[Json]:
    return [each["id"] for each in spool.waiting()]


def copies(folder: Path) -> list[tuple[str, float]]:
    return sorted(
        (json.loads(path.read_bytes())["id"], path.stat().st_mtime)
        for path in (folder / "sent").iterdir()
    )


def refuse(patch: pytest.MonkeyPatch, method: str, *files: Path) -> None:
    real = getattr(Path, method)

    def call(path: Path, *args: object) -> object:
        return failed() if path in files else real(path, *args)

    patch.setattr(Path, method, call)


def test_a_full_spool_lets_its_oldest_automatic_go_and_never_one_of_a_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ritmelli.reports.spool.time.time", lambda: START)
    asked = IDS[1:4]
    mixed = [report(each, by_person=each in asked) for each in IDS]
    waiting = seeded(tmp_path / "mixed" / "waiting", mixed[:22])
    spool = Spool(tmp_path / "mixed")
    assert names(spool) == IDS[:22] and all(map(spool.put, mixed[22:]))
    assert names(spool) == [*asked, *IDS[8:]]
    assert max(path.stat().st_mtime for path in waiting.iterdir()) < START + 22
    with monkeypatch.context() as other:
        refuse(other, "unlink", waiting / f"{IDS[8]}.json")
        assert spool.put(report("last")) and names(spool)[3:5] == [IDS[8], IDS[10]]
    of_a_person = [report(each, by_person=True) for each in IDS]
    waiting = seeded(tmp_path / "asked" / "waiting", of_a_person[:20])
    full = Spool(tmp_path / "asked")
    for name in ("read_bytes", "stat"):
        with monkeypatch.context() as disk_of_one:
            refuse(disk_of_one, name, waiting / f"{IDS[0]}.json")
            assert not full.put(of_a_person[20])
    assert (full.put(of_a_person[20]), names(full)) == (False, IDS[:20])
    full.drop(IDS[0])
    monkeypatch.setattr("ritmelli.reports.spool.time.time", lambda: START + 60)
    assert (full.put(of_a_person[20]), names(full)) == (True, IDS[1:21])
    assert max(path.stat().st_mtime for path in waiting.iterdir()) == START + 60
    waiting = seeded(tmp_path / "held" / "waiting", [mixed[0], *of_a_person[1:20]])
    held, stay = Spool(tmp_path / "held"), [*IDS[:5], *IDS[6:20]]
    with monkeypatch.context() as other:
        other.setattr(Path, "replace", refused)
        refuse(other, "unlink", waiting / f"{IDS[5]}.json")
        held.sent(IDS[5], START)
        with monkeypatch.context() as both:
            refuse(both, "iterdir", tmp_path / "held" / "sent")
            refuse(both, "unlink", *(waiting / f"{IDS[n]}.json" for n in (0, 20)))
            assert (held.put(of_a_person[20]), names(held)) == (False, stay)
            assert names(Spool(tmp_path / "held")) == IDS[:20]
        assert [held.put(each) for each in of_a_person[20:22]] == [True, False]
        assert len([*waiting.iterdir()]) == 20
    stay = [*stay[1:], *IDS[20:22]]
    assert (held.put(of_a_person[21]), names(Spool(waiting.parent))) == (True, stay)
    for first in (mixed[0], of_a_person[0]):
        waiting = tmp_path / f"past {first['by_person']}" / "waiting"
        past = Spool(seeded(waiting, [first, *of_a_person[1:21]]).parent)
        assert (past.put(report("error")), names(past)) == (False, IDS[:21])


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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = seeded(tmp_path / "sent", [report(each) for each in IDS[:20]], first=90)
    (sent / f"90-{IDS[0]}.json").rename(sent / f"90-{IDS[0]}.json.x1.tmp")
    before = copies(tmp_path)
    spool = Spool(tmp_path)
    assert spool.put(report("error", by_person=False, installation="a1"))
    assert spool.put(report("asked", by_person=True, installation="a1"))
    assert spool.put(report("alone", by_person=True, installation=None))
    with monkeypatch.context() as other:
        refuse(other, "iterdir", sent)
        with monkeypatch.context() as disk_of_one:
            refuse(disk_of_one, "stat", tmp_path / "waiting" / "error.json")
            refuse(disk_of_one, "unlink", tmp_path / "waiting" / "asked.json")
            spool.clear()
        assert names(spool) == ["error", "alone"]
        spool.clear()
    spool.sent("error", START + 60)
    assert (names(spool), copies(tmp_path)) == (["alone"], before)
    spool.sent("alone", START - 60.5)
    spool = Spool(tmp_path)
    again = {"later": START - 59.5, IDS[9]: START + 90.0}
    for each, at in again.items():
        assert spool.put(report(each))
        spool.sent(each, at)
    left = {IDS[n]: float(START + n) for n in range(2, 20)}
    left |= {"alone": START - 60.5, **again}
    assert copies(tmp_path) == sorted(left.items())
    monkeypatch.setattr(os, "utime", failed)
    refuse(monkeypatch, "unlink", sent / f"92-{IDS[2]}.json")
    (sent / "notes.json").write_text('{"id": "notes"}', "utf-8")
    stray_first = [sent / "notes.json", sent / "7-one.json"]
    assert in_the_order_they_left(stray_first) == [(7, "one", stray_first[1])]
    for each in ("third", "fourth"):
        assert spool.put(report(each))
        spool.sent(each, START)
    stay = [IDS[2], *IDS[4:20], "alone", "later", "third", "fourth", "notes"]
    assert [name for name, _ in copies(tmp_path)] == sorted(stay)


def test_a_disk_that_refuses_raises_nothing_and_put_tells_what_it_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = [report(each, installation="a1") for each in IDS[:20]]
    waiting = seeded(tmp_path / "waiting", full)
    torn = waiting / "torn.json"
    torn.write_bytes(b'{"id": "torn"')
    os.utime(torn, (0, 0))
    killed = waiting / "killed.json.x1.tmp"
    killed.write_bytes(b'{"id": "killed.json.x1"}')
    spool = Spool(tmp_path)
    with monkeypatch.context() as refusing:
        refusing.setattr(os, "utime", failed)
        refuse(refusing, "unlink", killed)
        assert spool.put(report("error")) and len([*waiting.iterdir()]) == 20
        full = [*full[2:], report("error")]
        assert spool.waiting() == full
    assert (spool.waiting(), torn.exists(), killed.exists()) == (full, False, False)
    for damaged in (b"[]", b'{"id": "tore"}', b"\xff"):
        torn.write_bytes(damaged)
        assert (Spool(tmp_path).waiting(), torn.exists()) == (full, False)
    for name in ("read_bytes", "stat"):
        with monkeypatch.context() as disk_of_one:
            refuse(disk_of_one, name, waiting / f"{IDS[7]}.json")
            assert spool.waiting() == [*full[:5], *full[6:]]
    with monkeypatch.context() as refusing:
        refusing.setattr(disk, "write_bytes", failed)
        assert (spool.put(report("other")), spool.waiting()) == (False, full)
    with monkeypatch.context() as refusing:
        refusing.setattr(Path, "iterdir", failed)
        spool.clear()
        assert (spool.put(report("other")), spool.waiting()) == (False, [])
        spool.sent(IDS[2], START)
    monkeypatch.setattr(disk, "write_bytes", failed)
    spool.sent(IDS[3], START)
    for n, method in ((4, "replace"), (5, "mkdir")):
        monkeypatch.setattr(Path, method, refused)
        spool.sent(IDS[n], START)
    monkeypatch.setattr(Path, "unlink", refused)
    spool.drop(IDS[6])
    assert (spool.waiting(), copies(tmp_path)) == (full[5:], [(IDS[3], START)])


def test_a_report_another_program_holds_open_goes_out_once_a_run_and_leaves_one_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spool = Spool(tmp_path)
    assert spool.put(report("held"))
    path = tmp_path / "waiting" / "held.json"
    with path.open("rb"), monkeypatch.context() as other:
        if not WINDOWS:
            other.setattr(Path, "replace", refused)
            refuse(other, "unlink", path)
        spool.sent("held", START)
        assert (spool.waiting(), names(Spool(tmp_path))) == ([], ["held"])
        for write in (failed, disk.write_bytes):
            other.setattr(disk, "write_bytes", write)
            Spool(tmp_path).sent("held", START + 60)
    assert (spool.waiting(), path.exists()) == ([], False)
    assert copies(tmp_path) == [("held", START + 60)]
    assert [each.name for each in (tmp_path / "sent").iterdir()] == ["2-held.json"]


def test_each_call_reads_and_changes_the_folder_in_its_turn_and_rests_between_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn, seen = Lock(), list[bool]()
    reads: list[str] = []
    full = [report(each, installation="a1") for each in IDS[:20]]
    waiting = seeded(tmp_path / "waiting", full)
    seeded(tmp_path / "sent", full, first=1)
    (tmp_path / "waiting" / "torn.json").write_bytes(b"[]")
    (tmp_path / "waiting" / "unreadable.json").mkdir()

    def watched(real: Callable[..., object]) -> Callable[..., object]:
        def call(path: Path, *args: object, **more: object) -> object:
            seen.append(turn.locked())
            if real.__name__ in ("read_bytes", "sleep"):
                reads.append(real.__name__)
            return real(path, *args, **more)

        def call(*args: object, **more: object) -> object:
            seen.append((name, turn.locked()))
            return real(*args, **more)

        monkeypatch.setattr(owner, name, call)

    monkeypatch.setattr("ritmelli.reports.spool.Lock", lambda: turn)
    for name in ("iterdir", "stat", "read_bytes", "replace", "unlink"):
        monkeypatch.setattr(Path, name, watched(getattr(Path, name)))
    monkeypatch.setattr(os, "utime", watched(os.utime))
    monkeypatch.setattr(disk, "write_bytes", watched(disk.write_bytes))
    monkeypatch.setattr(time, "sleep", watched(time.sleep))
    spool = Spool(tmp_path)
    put, sent = partial(spool.put, report("one")), partial(spool.sent, "one", START)
    calls = (put, spool.waiting, sent, partial(spool.drop, "one"), spool.clear)
    for n, call in enumerate(calls):
        for side in ("left", "right"):
            (waiting / f"torn {n} {side}.json").write_bytes(b"[]")
        seen.clear()
        call()
        assert seen and all(seen)
    assert ("read_bytes", "read_bytes") not in pairwise(reads)
    assert spool.waiting() == []
