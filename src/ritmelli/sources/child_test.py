import io
import json
import sys
from collections.abc import Callable, Mapping
from types import ModuleType
from typing import Any

import pytest

from ritmelli.sources import child


def echo(request: Mapping[str, Any], progress: Callable[[float], None]) -> object:
    progress(0.5)
    print(request["text"])
    return request["text"]


def gone(request: Mapping[str, Any], _: Callable[[float], None]) -> object:
    raise LookupError(f"{request['text']} is gone")


def tags(request: Mapping[str, Any], _: Callable[[float], None]) -> object:
    return {request["text"]}


def said(error: Exception) -> tuple[str, bool]:
    return f"said {error}", isinstance(error, LookupError)


def served(*requests: dict[str, Any]) -> list[dict[str, Any]]:
    out = io.StringIO()
    answers = {"echo": echo, "gone": gone, "tags": tags}
    child.serve(answers, said, [f"{json.dumps(each)}\n" for each in requests], out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_each_answer_has_the_id_of_its_request_and_the_progress_comes_first() -> None:
    assert served(
        {"id": 7, "op": "echo", "text": "one"},
        {"id": 8, "op": "echo", "text": "two"},
    ) == [
        {"id": 7, "progress": 0.5},
        {"id": 7, "result": "one"},
        {"id": 8, "progress": 0.5},
        {"id": 8, "result": "two"},
    ]


def test_an_unknown_op_keeps_the_child_and_said_picks_the_keep() -> None:
    assert served(
        {"id": 1, "op": "nope"},
        {"id": 2, "op": "gone", "text": "abcdefghijk"},
        {"id": 3, "op": "tags", "text": "abcdefghijk"},
        {"id": 4, "op": "echo", "text": "late"},
    ) == [
        {"id": 1, "error": "unknown request: nope", "keep": True},
        {"id": 2, "error": "said abcdefghijk is gone", "keep": True},
        {
            "id": 3,
            "error": "said Object of type set is not JSON serializable",
            "keep": False,
        },
    ]


def test_only_an_answer_the_source_misread_is_a_fault_worth_a_report(
    recorded: list[dict[str, Any]],
) -> None:
    errors = [LookupError(), KeyError(), TypeError(), AttributeError(), ValueError()]

    def fails(request: Mapping[str, Any], _: Callable[[float], None]) -> object:
        raise errors[request["id"]]

    lines = [json.dumps({"id": each, "op": "search"}) for each in range(5)]
    child.serve({"search": fails}, lambda _: ("", True), lines, io.StringIO())
    assert {told["where"] for told in recorded} == {"search"}
    assert [told["opens"] for told in recorded] == [True, True, True, True, False]


def test_no_name_no_such_source_or_no_input_exits_with_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert child.main([]) == 2
    assert child.main(["nada"]) == 2
    assert capsys.readouterr().err == "no source named nada\n"
    monkeypatch.setattr(sys, "stdin", None)
    assert child.main(["nada"]) == 2
    assert capsys.readouterr().err == ""


def test_the_child_runs_this_exe_or_this_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code = [sys.executable, "-m", "ritmelli.app", "--source", "youtube"]
    assert child.argv("youtube") == code
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert child.argv("youtube") == [sys.executable, "--source", "youtube"]


def test_a_source_reads_utf8_and_its_prints_go_to_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = ModuleType("ritmelli.sources.planted.source")
    vars(source).update(ANSWERS={"echo": echo}, said=said)
    monkeypatch.setitem(sys.modules, source.__name__, source)
    request = json.dumps({"id": 1, "op": "echo", "text": "ação"}, ensure_ascii=False)
    written, shown = io.BytesIO(), io.StringIO()
    monkeypatch.setattr(
        sys, "stdin", io.TextIOWrapper(io.BytesIO(request.encode()), "latin-1")
    )
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written, "ascii"))
    monkeypatch.setattr(sys, "stderr", shown)
    assert child.main(["planted"]) == 0
    lines = written.getvalue().splitlines()
    assert [json.loads(line) for line in lines] == [
        {"id": 1, "progress": 0.5},
        {"id": 1, "result": "ação"},
    ]
    assert shown.getvalue() == "ação\n"
