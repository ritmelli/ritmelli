import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.audio.mock import meter
from ritmelli.kernel import State
from ritmelli.machine.build import Build
from ritmelli.reports import compose, outline_test
from ritmelli.reports.allowlist_test import SECRETS, Raw, journaled, planted
from ritmelli.reports.compose import Context, Reports, WrittenBy
from ritmelli.reports.limits import BY_PERSON, Limits
from ritmelli.reports.outline import Outline
from ritmelli.reports.report import Report
from ritmelli.reports.spool import Spool
from ritmelli.reports.trace_test import HIDDEN, LOADS, PAIR
from ritmelli.storage import disk

NOW = WrittenBy("1.2.0", "c0", "10.0.26300")
BEFORE = WrittenBy("1.1.9", "b0", "10.0.22631")
MOVED = PAIR | {"line": 9999}
PAGE = {"file": "base.css", "function": "<anonymous>", "line": 0, "ours": True}
AT_REST = State({each: each() for each in outline_test.SLICES})
CONTEXT = Context(NOW, "3", "a1", (), AT_REST, None, {}, ())
HEALTH = journaled("health", process="app", code="playback.no_waveform", numbers={})
PLACES = ("mute", "skip", "play", "enqueue", "pair")


@pytest.fixture(autouse=True)
def a_quick_disk_and_a_still_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "fsync", Mock())
    now = {"at": "2026-12-28T16:41:07.001Z", "up": 5000.0}
    monkeypatch.setattr(compose, "stamped", now.__or__)


def on(folder: Path) -> Reports:
    limits = Limits(folder / "limits.json")
    return Reports(Spool(folder), limits, Build("1.2.0", "c0", "test"))


def waiting(folder: Path) -> list[Any]:
    kept = Spool(folder).waiting()
    assert None not in map(Report.read, kept)
    return [*kept]


def raised(kind: str, *frames: Raw, **more: Any) -> Raw:
    return {"type": kind, "frames": [*frames], "causes": [], **more}


def fault(kind: str = "TypeError", frame: Raw = PAIR, **more: Any) -> Raw:
    given: Raw = {"process": "app", "where": "pair", "fault": raised(kind, frame)}
    return journaled("fault", **given | more)


def drafted(reports: Reports, **more: Any) -> Raw:
    draft = reports.draft(CONTEXT._replace(**more))
    assert draft and Report.read(draft)
    return draft


def test_no_place_of_a_report_or_of_a_draft_lets_a_secret_out(tmp_path: Path) -> None:
    kinds = ("reason", "health", "stall", "child", "fault")
    for n, secret in enumerate(SECRETS):
        folder = tmp_path / f"{n}"
        reports = on(folder)
        strange = {"file": secret, "function": secret, "line": 1, "ours": True}
        numbers = {"errno": secret, secret: 1}
        link = raised(secret, strange, PAIR, MOVED, numbers=numbers)
        stuck = {"name": secret, "stuck": True, "frames": [strange, PAIR, MOVED]}
        given = fault(where=secret, fault=link | {"causes": [link]}, threads=[stuck])
        records = [
            planted(each, secret, **given | {"kind": each, "code": f"{each}.box"})
            for each in kinds
        ]
        slices = outline_test.SLICES
        context = CONTEXT._replace(
            state=State({s: outline_test.planted(s, secret, 7) for s in slices}),
            steps=[planted("step", secret, name=s, up=1) for s in ("mute", secret)],
            counted={secret: (1, {}), "app.up": (2, {secret: secret})},
            noted=[(each, BEFORE) for each in records],
        )
        assert [reports.open(each, context) for each in records] == [True] * 5
        draft = reports.draft(context)
        assert draft and reports.keep(draft, "") == "kept"
        files = [each.read_text("utf-8") for each in folder.rglob("*.json")]
        assert len(files) == 7
        assert [each for each in SECRETS if each in " ".join(files)] == []
        *automatic, asked = waiting(folder)
        opened = [each["opened"] for each in automatic]
        for told, moved in ((opened, HIDDEN), (asked["noted"], MOVED)):
            assert [each["kind"] for each in told] == [*kinds]
            stacks = [*told[2]["stacks"], told[4]["fault"]["frames"]]
            assert stacks == [[HIDDEN, PAIR, moved]] * 2
        assert {each["version"] for each in asked["noted"]} == {BEFORE.version}


def test_a_record_opens_a_report_with_the_build_that_wrote_it(tmp_path: Path) -> None:
    reports = on(tmp_path)
    ran = (("skip", 809.3), ("gone", 811), ("pair", 812.5))
    context = CONTEXT._replace(
        written_by=BEFORE,
        steps=[journaled("step", name=name) | {"up": up} for name, up in ran],
        meter=meter(1, 2.0),
        counted={"app.up": (2, dict.fromkeys("abcd", 1))},
        noted=[(fault(), NOW)],
    )
    causes = [{"type": "Fulano", "frames": [PAIR]}]
    left = raised("TypeError", MOVED, causes=[causes[0] | {"type": "other"}])
    broke = left | {"causes": causes, "numbers": {"errno": 13, "pid": 1}}
    assert reports.open(fault(fault=broke, job="Wait"), context)
    [report] = waiting(tmp_path)
    outline = Outline.of(AT_REST, meter(1, 2.0))
    told = {"kind": "fault", "process": "app", "where": "pair"}
    assert report == {
        "format": 1,
        "id": report["id"],
        "at": "2026-12-28T14:00Z",
        "by_person": False,
        "said": None,
        "text": "3",
        **BEFORE._asdict(),
        "channel": "test",
        "installation": "a1",
        "seen": 30,
        "left_out": outline.left_out + 1 + 1 + 1 + 1 + 4,
        "opened": told | {"numbers": {"errno": 13}, "fault": left},
        "noted": [],
        "steps": [{"name": "skip", "ago": 3.2}, {"name": "pair", "ago": 0}],
        "outline": outline.fields,
        "sound": outline.sound,
        "counted": {"app.up": {"times": 2, "numbers": {}}},
    }
    last = Limits(tmp_path / "limits.json").last
    assert last and last.isoformat() == "2026-12-28T14:03:11.204000+00:00"


def test_a_draft_notes_the_last_records_and_goes_as_it_was_read(tmp_path: Path) -> None:
    reports, unlisted = on(tmp_path), journaled("invented")
    rebuilt = NOW._replace(commit=BEFORE.commit)
    noted = [(fault(where=each, frame=MOVED), rebuilt) for each in PLACES[:3]]
    threads = [{"stuck": True, "frames": [PAIR]}, {"name": "fulano", "frames": [PAIR]}]
    stall = journaled("stall", process="app", code="stall.box", threads=threads)
    noted += [(each, NOW) for each in (unlisted, {"kind": "fault"}, stall)]
    updated = NOW._replace(windows=BEFORE.windows)
    noted.append((fault("LoadError", PAGE, process="screen"), updated))
    ran = (("DeckStarted", 0), ("DeckEnded", 4842))
    steps = [journaled("step", name=name) | {"up": up} for name, up in ran]
    bare, draft = drafted(reports), drafted(reports, noted=noted, steps=steps)
    assert not [*tmp_path.iterdir()]
    told: Raw = {"process": "app", "numbers": {}, "at": "2026-12-28T14:00Z"}
    broke = told | {"kind": "fault", "where": "pair"}
    moved = {"where": "play", "fault": raised("TypeError", MOVED), **rebuilt._asdict()}
    page = {"process": "screen", "fault": raised("LoadError", PAGE)}
    assert draft["noted"] == [
        broke | moved,
        told | {"kind": "stall", "code": "stall.box", "stacks": [[PAIR]]},
        broke | page | updated._asdict(),
    ]
    assert bare["left_out"] == Outline.of(AT_REST, None).left_out
    assert draft["left_out"] == bare["left_out"] + len(unlisted) + 1 + 1
    asked = {"by_person": True, "opened": None, "seen": 1, "at": "2026-12-28T16:00Z"}
    assert draft == draft | asked | NOW._asdict()
    assert [each["ago"] for each in draft["steps"]] == [600, 120]
    sent = ((bare, ""), (draft, "não toca"), (bare, "again"))
    assert [reports.keep(*each) for each in sent] == ["kept"] * 3
    assert waiting(tmp_path) == [bare, draft | {"said": "não toca"}]


def test_a_draft_past_its_most_bytes_loses_its_oldest_records(tmp_path: Path) -> None:
    reports, link = on(tmp_path), raised("TypeError", *[PAIR] * 50)
    broke = link | {"causes": [link] * 3}
    noted = [(fault(where=each, fault=broke), NOW) for each in PLACES]
    draft = drafted(reports, noted=noted)
    room = "3" + "x" * (50 * 1024 - len(json.dumps(draft)))
    texts = (room, room + "x")
    longer = [drafted(reports, noted=noted, text=each) for each in texts]
    left = [[each["where"] for each in made["noted"]] for made in (draft, *longer)]
    assert left == [["enqueue", "pair"], ["enqueue", "pair"], ["pair"]]
    assert longer[1]["left_out"] == draft["left_out"] + len(draft["noted"][0])


def test_a_report_that_is_not_kept_gives_its_place_back_and_raises_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[Raw]
) -> None:
    reports = on(tmp_path)
    for unlisted in (journaled("invented"), fault(process="fulano")):
        assert not reports.open(unlisted, CONTEXT)
    assert not [*tmp_path.iterdir()]
    asked = [drafted(reports) for _ in range(int(BY_PERSON) + 1)]
    with monkeypatch.context() as full:
        full.setattr(disk, "write_bytes", Mock(side_effect=OSError(28, "Full")))
        assert not reports.open(fault(), CONTEXT)
        assert reports.keep(asked[0], "") == "unsaved"
    assert not recorded
    torn = CONTEXT._replace(steps=({},))
    failed = [reports.open(fault(), torn), reports.draft(torn), reports.keep({}, "")]
    assert failed == [False, None, "unsaved"]
    assert [each["code"] for each in recorded] == ["reports.failed"] * 3
    at = {"KeyError": "phone.load", "OSError": "public.load", "EOFError": "phone.load"}
    of_devices = [fault(kind, where=place) for kind, place in at.items()]
    once = {name: value for name, value in HEALTH.items() if name != "more"}
    given = [fault(), fault(), fault(frame=LOADS), *of_devices, once, fault("TabError")]
    opened = [reports.open(each, CONTEXT) for each in given]
    assert opened == [True, False, True, True, True, False, True, False]
    assert [each["seen"] for each in waiting(tmp_path)] == [90, 30, 30, 30, 1]
    kept = [reports.keep(each, "") for each in asked]
    assert kept == ["kept"] * int(BY_PERSON) + ["limit"]
