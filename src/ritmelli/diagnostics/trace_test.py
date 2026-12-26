import json
from collections.abc import Callable
from itertools import pairwise
from types import CodeType
from typing import Any

import pytest
from aiohttp import ClientConnectionResetError
from aiohttp.http_exceptions import InvalidHeader

from ritmelli.diagnostics.trace import by_the_other_side, placed, traced

SECRETS = (
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    r"C:\Users\fulano\Music\Nome Secreto.m4a",
    "tok_segredo",
)


def plays(title: str, play: Callable[[str], object], left: int, /) -> None:
    if left:
        return plays(title, play, left - 1)
    try:
        raise OSError(2, title, title)
    except OSError:
        play(title)


def here(code: CodeType, after: int, /) -> dict[str, Any]:
    file, line = "diagnostics/trace_test.py", code.co_firstlineno + after
    return {"file": file, "function": code.co_name, "line": line, "ours": True}


def test_a_fault_has_its_last_lines_and_what_came_before_it_and_no_text() -> None:
    song = r"C:\Users\fulano\Music\Nome Secreto.py"
    found: dict[str, Any] = {}
    exec(compile("def play(title):\n    int(title)", song, "exec"), found)
    with pytest.raises(ValueError) as caught:
        plays(" ".join(SECRETS), found["play"], 60)
    deep, last = [here(plays.__code__, 2)] * 48, here(plays.__code__, 6)
    outside = {"file": "other", "function": "play", "line": 2, "ours": False}
    before = {"type": "FileNotFoundError", "frames": [here(plays.__code__, 4)]}
    assert traced(caught.value) == {
        "type": "ValueError",
        "frames": [*deep, last, outside],
        "causes": [before],
        "numbers": {"errno": 2},
    }


def test_a_fault_keeps_the_nearest_causes_and_a_cycle_of_causes_ends() -> None:
    def causes(*errors: BaseException) -> list[str]:
        for error, cause in pairwise(errors):
            error.__cause__ = cause
        return [each["type"] for each in traced(errors[0])["causes"]]

    five = [ValueError(), KeyError(), OSError(), TypeError(), IndexError()]
    assert causes(*five) == ["KeyError", "OSError", "TypeError"]
    again = ValueError()
    assert causes(again, KeyError(), again) == ["KeyError"]


def test_only_the_listed_numbers_enter_and_the_nearest_error_wins() -> None:
    class Ended(Exception):
        errno, winerror, status, returncode, verify_code = 2, 32, 403, 9, 20
        pid, cmd = 4012, "Nome Secreto"

    numbers = {"errno": 2, "winerror": 32, "http": 403, "exit": 9, "verify_code": 20}
    assert traced(Ended())["numbers"] == numbers
    wrapped, near = ValueError(), OSError(13, "")
    wrapped.__cause__, near.__cause__ = near, Ended()
    nearest = numbers | {"errno": 13}
    assert traced(wrapped)["numbers"] == traced(near)["numbers"] == nearest


def test_a_file_loses_the_folder_of_the_person() -> None:
    files = {
        r"ritmelli\transports\run.py": ("transports/run.py", True),
        "app.py": ("app.py", True),
        r"C:\fulano\Lib\site-packages\aiohttp\web.py": ("aiohttp/web.py", False),
        json.loads.__code__.co_filename: ("json/__init__.py", False),
        "<frozen importlib._bootstrap>": ("<frozen importlib._bootstrap>", False),
        "<attrs generated init aiohttp.TraceConfig>": ("other", False),
        "/home/fulano/play.py": ("other", False),
        "C:/fulano/play.py": ("other", False),
    }
    assert {file: placed(file) for file in files} == files


def test_the_other_side_broke_it_only_with_no_line_of_ours_on_the_way() -> None:
    def raised(error: Exception, file: str) -> Exception:
        code = compile("raise error", file, "exec")
        with pytest.raises(type(error)) as caught:
            exec(code, {"error": error.with_traceback(None)})
        return error.with_traceback(caught.tb.tb_next)

    library, ours = "asyncio/proactor_events.py", "ritmelli/transports/http_local.py"
    given = [
        ClientConnectionResetError(),
        ConnectionAbortedError(),
        BrokenPipeError(),
        InvalidHeader("Host"),
    ]
    assert all(by_the_other_side(raised(each, library)) for each in given)
    assert not any(by_the_other_side(raised(each, ours)) for each in given)
    assert not by_the_other_side(raised(ValueError(), library))
