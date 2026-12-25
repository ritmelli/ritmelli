import io
import json
import math
from collections.abc import Iterator

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls
from ritmelli.diagnostics.outside import Json

type Told = list[calls.Record]


def framed(file: str, function: str, line: int = 16) -> Json:
    return {"file": file, "function": function, "line": line, "ours": line == 0}


PLACE = framed("features/queue/place.py", "place")
FAULT: dict[str, Json] = {
    "kind": "fault",
    "opens": False,
    "where": "voice-changer",
    "more": 29,
    "fault": {
        "type": "OSError",
        "frames": [
            framed("aiohttp/_http_parser.pyx", "HttpParser.feed_data"),
            framed("<frozen importlib._bootstrap>", "<module>"),
            framed("<string>", "<lambda>"),
        ],
        "causes": [{"type": "KeyError", "frames": [PLACE]}],
        "numbers": {"errno": 2},
    },
}
PAGE_FAULT: dict[str, Json] = {
    "kind": "fault",
    "opens": True,
    "where": "phone.error",
    "fault": {
        "type": "TypeError",
        "frames": [framed("layouts/desk-tabs.css", "<anonymous>", 0)],
        "causes": [],
        "numbers": {},
    },
}
STALL: dict[str, Json] = {
    "kind": "stall",
    "opens": True,
    "code": "stall.convert_late",
    "numbers": {"lasted_seconds": 1.5},
    "threads": [
        {"name": "Thread-9 (_drain)", "stuck": True, "frames": [PLACE]},
        {"name": "Thread-12 (<lambda>)", "stuck": False, "frames": []},
        {"name": "ritmelli-lap.1", "frames": []},
        {"name": "<unnamed>", "frames": []},
    ],
}
CODED = {name: STALL[name] for name in ("opens", "code", "numbers")}
RECORDS: list[dict[str, Json]] = [
    FAULT,
    PAGE_FAULT,
    STALL,
    {"kind": "child", "opens": False, "numbers": {"exit": -11, "late": True}},
    {"kind": "reason", **CODED, "code": "mic_setup.did_not_end"},
    {"kind": "health", **CODED},
]
NEVER = [
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    r"C:\Users\fulano\Music\Nome Secreto.m4a",
    "/home/fulano/play.py",
    "<frozen Nome Secreto>",
    "夜に駆ける",
    None,
    math.nan,
    -math.inf,
    2**53 + 1,
]


def noted(given: Json, /) -> Json:
    """given with a field that the app does not know in each of its parts."""
    if isinstance(given, list):
        return [noted(each) for each in given]
    if not isinstance(given, dict):
        return given
    parts = {n: each if n == "numbers" else noted(each) for n, each in given.items()}
    return parts | {"note": "Nome Secreto"}


def torn(given: Json, wrong: str | float | None, /) -> Iterator[Json]:
    """given, once for each of its parts, with wrong in the place of that part."""
    yield wrong
    if isinstance(given, list):
        for at, each in enumerate(given):
            yield from ([*given[:at], t, *given[at + 1 :]] for t in torn(each, wrong))
    if isinstance(given, dict):
        for name, each in given.items():
            yield from (given | {name: t} for t in torn(each, wrong))
            if name == "numbers" and isinstance(wrong, str):
                named: Json = {wrong: 1}
                yield given | {name: named}


def test_what_a_child_tells_comes_back_the_same_from_the_one_who_read_it(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    stderr = io.StringIO()
    monkeypatch.setattr("sys.stderr", stderr)
    diagnostics.to_stderr()
    with pytest.raises(ValueError) as caught:
        json.loads("Nome Secreto")
    diagnostics.fault(caught.value, "resolve")
    diagnostics.reason("youtube.attested", took_seconds=1.5)
    diagnostics.health("deck.stuck", opens=True, seconds=1.5)
    diagnostics.child("deno", opens=True, seconds=312, exit=-11)
    calls.record_with(recorded.append)
    lines = stderr.getvalue().splitlines()
    sent = [json.loads(line.partition(" ")[2]) for line in lines]
    ended = {"exit": -11, "seconds": 312}
    assert (sent[-1]["process"], sent[-1]["numbers"]) == ("deno", ended)
    assert [diagnostics.relayed("source", line) for line in lines] == [True] * 4
    now = {"at": "", "up": 0, "process": "source"}
    assert [told | now for told in recorded] == [each | now for each in sent]
    assert {told["process"] for told in recorded} == {"source"}


def test_a_record_enters_with_the_fields_the_app_knows_and_no_other(
    recorded: Told,
) -> None:
    for given in RECORDS:
        assert diagnostics.passed("screen", noted(given))
        told = recorded.pop()
        del told["at"], told["up"]
        assert told == given | {"process": "screen"}


def test_one_part_out_of_its_shape_refuses_the_whole_record(recorded: Told) -> None:
    for given in RECORDS:
        for wrong in NEVER:
            for each in torn(given, wrong):
                assert not diagnostics.passed("screen", each), each
        for name in given.keys() - {"more"}:
            left = {n: each for n, each in given.items() if n != name}
            assert not diagnostics.passed("screen", left), name
    assert not diagnostics.passed("screen", {**STALL, "code": "tok_segredo"})
    assert not diagnostics.passed("screen", {**STALL, "numbers": {"dQw4w9WgXcQ": 1}})
    assert recorded == []


def test_any_other_line_of_a_child_is_plain_text(recorded: Told) -> None:
    whole = json.dumps(PAGE_FAULT)
    others = [{**STALL, "kind": kind} for kind in ("start", "step", "crash", "end")]
    lines = [
        "",
        "fault",
        "ERROR: Nome Secreto",
        f"note {whole}",
        f"fault {whole[:-1]}",
        f"fault {'[' * 100_000}",
        "fault []",
        'fault {"kind": ["fault"]}',
        *(f"fault {json.dumps(each)}" for each in others),
        *(f"{each['kind']} {json.dumps(each)}" for each in others),
    ]
    assert [line for line in lines if diagnostics.relayed("source", line)] == []
    assert recorded == []


def test_a_record_goes_up_to_each_limit_and_no_further(recorded: Told) -> None:
    def taken(
        letters: int, frames: int, causes: int, numbers: int, threads: int, number: int
    ) -> bool:
        link = {"type": "E" * letters, "frames": [PLACE] * frames}
        named = {"n" * (n + 1): number for n in range(numbers)}
        fault = {**link, "causes": [link] * causes, "numbers": named}
        thread: Json = {"name": "MainThread", "frames": [PLACE]}
        stall = {**STALL, "threads": [thread] * threads}
        both = ({**PAGE_FAULT, "more": number, "fault": fault}, stall)
        return all(diagnostics.passed("source", each) for each in both)

    assert taken(200, 50, 3, 12, 24, 2**53)
    assert not taken(201, 50, 3, 12, 24, 1)
    assert not taken(200, 51, 3, 12, 24, 1)
    assert not taken(200, 50, 4, 12, 24, 1)
    assert not taken(200, 50, 3, 13, 24, 1)
    assert not taken(200, 50, 3, 12, 25, 1)
    assert not taken(200, 50, 3, 12, 24, -1)


def test_a_fault_that_another_process_repeats_is_told_once_in_a_while(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [0.0]
    monkeypatch.setattr(calls.time, "monotonic", lambda: clock[0])
    line = f"fault {json.dumps(PAGE_FAULT)}"
    for second in range(180):
        clock[0] = float(second)
        assert diagnostics.relayed("source", line)
        assert diagnostics.passed("updater", PAGE_FAULT)
    told = [(each["process"], each.get("more")) for each in recorded]
    assert told[::2] == [("source", None), ("source", 59), ("source", 59)]
    assert told[1::2] == [("updater", None), ("updater", 59), ("updater", 59)]
