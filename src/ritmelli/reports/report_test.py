import json
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from typing import Any

import pytest

from ritmelli.reports.crash_event import Module
from ritmelli.reports.report import Report

NOW = datetime(2025, 6, 15, 14, 20, 30, tzinfo=UTC).timestamp()
REPORT: dict[str, Any] = json.loads("""{
"format": 1, "id": "1f", "at": "2025-06-15T14:00Z", "by_person": false, "said": null,
"text": "3", "version": "1.2.0", "commit": "c0", "channel": "production",
"windows": "10.0.26300", "installation": "2b", "seen": 2, "left_out": 81, "noted": [],
"opened": {"kind": "health", "code": "playback.no_waveform", "process": "app",
  "numbers": {"kept": 1, "kept_under_stream": 1}},
"steps": [
  {"ago": 120, "name": "Resolve", "of": "queue", "fields": {"similar": true}},
  {"ago": 3.2, "name": "volume", "role": "phone", "result": "ok", "ms": 3.1, "times": 9,
   "fields": {"step": "up"}},
  {"ago": 1, "name": "PositionRead", "result": "defect", "counted": 12}],
"outline": {"playback.status": "loading", "queue.items": 4, "autoplay.on": true},
"sound": {"dry_outs": 2, "lap_max_ms": 71.0, "ring": true},
"counted": {"child.ffmpeg": {"times": 3, "numbers": {"http": 403}}}}""")
EVENT = json.loads("""{
"event_id": "1f", "timestamp": "2025-06-15T14:00:00+00:00", "platform": "python",
"level": "error", "release": "ritmelli@1.2.0", "environment": "production",
"sdk": {"name": "ritmelli.python", "version": "1.2.0", "settings": {"infer_ip": "never"}},
"tags": {"process": "app", "commit": "c0", "windows": "10.0.26300", "text": "3"},
"user": {"id": "2b"}, "fingerprint": ["playback.no_waveform"],
"logentry": {"formatted": "playback.no_waveform"}, "threads": {"values": []},
"breadcrumbs": {"values": [
  {"category": "step", "message": "Resolve",
   "data": {"ago": 120, "of": "queue", "fields": {"similar": true}}},
  {"category": "step", "message": "volume",
   "data": {"ago": 3.2, "role": "phone", "result": "ok", "ms": 3.1, "times": 9,
            "fields": {"step": "up"}}},
  {"category": "step", "message": "PositionRead",
   "data": {"ago": 1, "result": "defect", "counted": 12}}]},
"contexts": {
  "report": {"seen": 2, "left_out": 81},
  "opened": {"kind": "health", "code": "playback.no_waveform", "process": "app",
    "numbers": {"kept": 1, "kept_under_stream": 1}},
  "outline": {"playback.status": "loading", "queue.items": 4, "autoplay.on": true},
  "sound": {"dry_outs": 2, "lap_max_ms": 71.0, "ring": true},
  "counted": {"child.ffmpeg": {"times": 3, "numbers": {"http": 403}}}}}""")
PAIR = {"file": "features/pairing/pair.py", "function": "apply", "line": 64}
OURS = PAIR | {"ours": True}
LIBRARY = {"file": "yt_dlp/YoutubeDL.py", "line": 1700}
STALL = {"kind": "stall", "code": "stall.interpreter", "process": "app"}
STACKS = {"numbers": {"seconds": 10.0}, "stacks": [[LIBRARY, OURS], [OURS]]}
CHILD = {"kind": "child", "process": "source", "numbers": {"exit": 1, "seconds": 310}}


def fault(*frames: dict[str, Any], **more: Any) -> dict[str, Any]:
    raised = {"type": "TypeError", "frames": [*frames], **more}
    return {"kind": "fault", "process": "app", "where": "pair", "fault": raised}


def lines(**changes: Any) -> list[Any]:
    report = Report.read(REPORT | changes)
    assert report is not None
    head, item, event, end = report.envelope(NOW).split(b"\n")
    assert not end
    assert json.loads(item) == {"type": "event", "length": len(event)}
    return [json.loads(head), json.loads(event)]


def test_an_envelope_holds_the_report_whole_and_nothing_else() -> None:
    sent_at = "2025-06-15T14:20:30+00:00"
    assert lines() == [{"event_id": "1f", "sent_at": sent_at}, EVENT]


def test_a_fault_gives_its_oldest_cause_first_with_the_lines_of_each() -> None:
    unread = {"type": "KeyError", "frames": [{"file": "other"}]}
    causes: list[Any] = [unread, {"type": "NotReady", "frames": []}]
    opened = fault(OURS, LIBRARY, causes=causes) | {"numbers": {"http": 403}}
    _, event = lines(opened=opened)
    ours = {"filename": PAIR["file"], "function": "apply", "lineno": 64, "in_app": True}
    library = {"filename": LIBRARY["file"], "lineno": 1700, "in_app": False}
    other = {"filename": "other", "in_app": False}
    assert event["exception"]["values"] == [
        {"type": "NotReady"},
        {"type": "KeyError", "stacktrace": {"frames": [other]}},
        {"type": "TypeError", "stacktrace": {"frames": [ours, library]}},
    ]
    told = {"kind": "fault", "process": "app", "where": "pair"}
    assert event["contexts"]["opened"] == {**told, "numbers": {"http": 403}}


def test_two_faults_are_one_problem_by_our_last_function_never_by_its_line() -> None:
    read = OURS | {"function": "read"}
    cases = [(OURS, LIBRARY), (read, OURS | {"line": 70}), (LIBRARY,), ()]
    assert [lines(opened=fault(*each))[1]["fingerprint"] for each in cases] == [
        ["TypeError", "features/pairing/pair.py apply"],
        ["TypeError", "features/pairing/pair.py apply"],
        ["TypeError", "yt_dlp/YoutubeDL.py"],
        ["TypeError"],
    ]


def test_a_stall_numbers_its_threads_and_a_child_groups_by_its_exit() -> None:
    [_, stall], [_, child] = lines(opened=STALL | STACKS), lines(opened=CHILD)
    threads = stall["threads"]["values"]
    traces = [[f["lineno"] for f in each["stacktrace"]["frames"]] for each in threads]
    assert [each["id"] for each in threads] == [1, 2]
    assert traces == [[1700, 64], [64]]
    assert child["logentry"] == {"formatted": "child.source"}
    assert child["fingerprint"] == ["source", "1"]
    late = CHILD | {"numbers": {"late": 1, "seconds": 60}}
    reason = {"kind": "reason", "code": "command.timed_out", "process": "app"}
    assert lines(opened=late)[1]["fingerprint"] == ["source"]
    assert lines(opened=reason)[1]["fingerprint"] == ["command.timed_out"]


def test_a_report_the_person_asks_for_takes_the_text_and_what_was_noted() -> None:
    at = {"at": "2025-06-15T13:00Z"}
    build = at | {"version": "1.1.9", "commit": "d1", "windows": "10.0.22631"}
    noted = [fault(OURS, {"file": "other"}) | build, STALL | STACKS | at]
    asked = {"by_person": True, "opened": None, "installation": None, "noted": noted}
    _, event = lines(said="não toca", **asked)
    place = "features/pairing/pair.py:64 apply"
    told = {"kind": "fault", "process": "app", "where": "pair", **build}
    raised = [{"type": "TypeError", "frames": [place, "other"]}]
    threads = [{"frames": ["yt_dlp/YoutubeDL.py:1700", place]}, {"frames": [place]}]
    whole = EVENT["contexts"].keys() - {"opened"}
    assert {k: v for k, v in event["contexts"].items() if k not in whole} == {
        "said": {"text": "não toca"},
        "noted_1": told | {"traces": raised},
        "noted_2": STALL | at | {"numbers": {"seconds": 10.0}, "traces": threads},
    }
    assert event["logentry"] == {"formatted": "report asked by the person"}
    assert (event["level"], event["fingerprint"]) == ("info", ["1f"])
    assert not {"user", "exception", "threads"} & event.keys()
    assert "process" not in event["tags"]
    assert event["sdk"] == EVENT["sdk"]


def test_no_report_asks_for_the_address_and_a_file_out_of_shape_reads_as_none() -> None:
    page = fault({"file": "base.css", "line": 0}) | {"process": "screen"}
    _, event = lines(opened=page)
    assert event["platform"] == "javascript"
    assert event["sdk"] == EVENT["sdk"]
    names = ("value", "module", "vars", "extra", "request", "server_name", "ip_address")
    assert not [name for name in names if f'"{name}"' in json.dumps(event)]
    report = Report.read(REPORT | {"opened": page})
    assert report and report.opened and report.opened.fault
    [step, *_], [counted] = report.steps, report.counted.values()
    [frame] = report.opened.fault.frames
    parts = (report, report.opened, frame, step, counted, Module("voz.dll"))
    fields = ("id", "kind", "file", "name", "times", "version")
    for name, each in zip(fields, parts, strict=True):
        with pytest.raises(FrozenInstanceError):
            setattr(each, name, "")
    unread: dict[str, Any] = {"opened": CHILD | {"kind": "step"}}
    wrong = [{"format": 2}, {"title": "Nome Secreto"}, {"at": "now"}, {"seen": None}]
    assert [Report.read(REPORT | each) for each in (unread, *wrong)] == [None] * 5
