import io
import json
import math
from collections.abc import Iterator

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.outside import Json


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
        {"name": "ritmelli-lap", "frames": []},
        {"frames": []},
    ],
}
OF_FFMPEG: dict[str, Json] = {
    "kind": "child",
    "opens": False,
    "process": "ffmpeg",
    "numbers": {"exit": -11, "late": True},
}
CODED = {name: STALL[name] for name in ("opens", "code", "numbers")}
RECORDS: list[dict[str, Json]] = [
    FAULT,
    PAGE_FAULT,
    STALL,
    OF_FFMPEG,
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
    diagnostics.child("ffmpeg", opens=False, seconds=3.5, exit=1)
    calls.record_with(recorded.append)
    lines = stderr.getvalue().splitlines()
    sent = [json.loads(line.partition(" ")[2]) for line in lines]
    ended = [(each["process"], each["opens"], each["numbers"]) for each in sent[-2:]]
    assert ended == [
        ("deno", True, {"exit": -11, "seconds": 312}),
        ("ffmpeg", False, {"exit": 1, "seconds": 3.5}),
    ]
    assert [diagnostics.relayed("analysis", line) for line in lines] == [True] * 5
    now = {"at": "", "up": 0, "process": ""}
    assert [told | now for told in recorded] == [each | now for each in sent]
    named = [told["process"] for told in recorded]
    assert named == ["analysis", "analysis", "analysis", "deno", "ffmpeg"]


def test_a_record_enters_with_the_fields_the_app_knows_and_no_other(
    recorded: Told,
) -> None:
    for given in RECORDS:
        assert diagnostics.passed("screen", noted(given))
        told = recorded.pop()
        del told["at"], told["up"]
        assert told == {"process": "screen"} | given


def test_one_part_out_of_its_shape_refuses_the_whole_record(recorded: Told) -> None:
    for given in RECORDS:
        for wrong in NEVER:
            for each in torn(given, wrong):
                assert not diagnostics.passed("screen", each), each
        for name in given.keys() - {"more"}:
            left = {n: each for n, each in given.items() if n != name}
            assert not diagnostics.passed("screen", left), name
    assert not diagnostics.passed("screen", {**STALL, "code": "tok_segredo"})
    for name in ("fulano.silva", "<fulano>", "Thread-9 (Nome Secreto)"):
        named: Json = [{"name": name, "frames": []}]
        assert not diagnostics.passed("screen", {**STALL, "threads": named}), name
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


def test_a_fault_that_another_process_repeats_is_left_out_and_is_still_a_record(
    recorded: Told,
) -> None:
    assert [diagnostics.passed("updater", PAGE_FAULT) for _ in range(2)] == [True, True]
    assert len(recorded) == 1
