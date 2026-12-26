import json
import json.tool
import sys
from collections.abc import Callable
from importlib.machinery import ModuleSpec
from importlib.util import find_spec
from pathlib import Path
from traceback import extract_tb
from types import ModuleType
from typing import Any

import pytest
from aiohttp.http_parser import HttpRequestParser

from ritmelli.features.pairing.pair import Pair
from ritmelli.features.pairing.state import PairingState
from ritmelli.kernel import State
from ritmelli.reports import trace
from ritmelli.reports.spool import PAUSE
from ritmelli.reports.trace import OTHER, TYPES_OF_A_CHILD, Trace
from ritmelli.update import verify

SECRETS = (
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    r"C:\Users\fulano\Music\Nome Secreto.m4a",
    "tok_segredo",
    "Users/fulano/Music/x.py",
)
OURS = Path(__file__).parents[1]
PYTHON = Path(json.__file__).parents[1]
HIDDEN = {"file": OTHER, "ours": False}


def frame(file: str, function: str, line: int, ours: bool = False) -> dict[str, Any]:
    return {"file": file, "function": function, "line": line, "ours": ours}


PAIR = frame(
    "features/pairing/pair.py", "apply", Pair.apply.__code__.co_firstlineno, True
)
LOADS = frame("json/__init__.py", "loads", json.loads.__code__.co_firstlineno)


def fault_of(work: Callable[[], object]) -> dict[str, Any]:
    """The fault of an error as the app records it, without the two lines of this
    file."""
    try:
        work()
    except Exception as error:
        frames: list[dict[str, Any]] = []
        for line in extract_tb(error.__traceback__)[2:]:
            ours = Path(line.filename).is_relative_to(OURS)
            file = Path(line.filename).relative_to(OURS if ours else PYTHON).as_posix()
            frames.append(frame(file, line.name, line.lineno or 0, ours))
        return {"type": type(error).__name__, "frames": frames, "causes": []}
    raise AssertionError("it did not fail")


def test_a_real_error_goes_whole_but_for_a_function_the_app_cannot_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = State().put(PairingState(code="é"))
    ours = fault_of(lambda: Pair("1").apply(state))
    main = frame("json/tool.py", "main", json.tool.main.__code__.co_firstlineno)
    broken = fault_of(lambda: json.loads("{"))
    did = list[float | str]()

    def found(module: str) -> ModuleSpec | None:
        did.append(module)
        return find_spec(module)

    monkeypatch.setattr(trace, "sleep", did.append)
    monkeypatch.setattr(trace, "find_spec", found)
    causes: list[dict[str, Any]] = [
        {"type": broken["type"], "frames": broken["frames"]},
        {"type": "NativeCrash", "frames": [main]},
        {"type": "CertificateVerifyError", "frames": []},
        {"type": "RequestError", "frames": []},
    ]
    fault = ours | {"causes": causes}
    assert ours["frames"][-1]["file"] == PAIR["file"]
    assert Trace.of(fault, "app", True) == (fault, 0)
    assert {*did[::2]} == {PAUSE}
    assert verify.Refused.__name__ in TYPES_OF_A_CHILD
    monkeypatch.delitem(sys.modules, "json.tool")
    monkeypatch.setitem(sys.modules, "clr", ModuleType("clr"))
    compiled = HttpRequestParser.__module__
    parser = f"{compiled.replace('.', '/')}.pyx"
    unread = [
        main,
        frame(parser, f"{compiled}.HttpParser.feed_data", 723),
        frame("clr.py", "<module>", 6),
    ]
    kept = [{name: each[name] for name in ("file", "line", "ours")} for each in unread]
    told = Trace.of(ours | {"frames": unread}, "app", True)
    assert told == (ours | {"frames": kept}, len(unread))


def test_a_planted_secret_goes_in_no_field_of_a_stack_of_python() -> None:
    for secret in SECRETS:
        frames = [
            frame(secret, secret, 1, ours=True),
            frame(secret, secret, 1),
            PAIR | {"function": secret},
            LOADS | {"line": secret},
            LOADS | {"function": secret},
            frame("yt_dlp/YoutubeDL.py", secret, 1),
        ]
        link = {"type": secret, "frames": frames}
        loads = {"file": LOADS["file"], "line": LOADS["line"], "ours": False}
        download = {"file": "yt_dlp/YoutubeDL.py", "line": 1, "ours": False}
        kept = {"type": OTHER, "frames": [HIDDEN] * 4 + [loads, download]}
        causes = [link | {"type": "Fulano"}]
        told = Trace.of(link | {"causes": causes}, "source", True)
        assert told == (kept | {"causes": [kept]}, 14)


def test_a_line_of_ours_that_another_build_recorded_is_checked_by_its_form() -> None:
    moved = [
        PAIR | {"line": 9999},
        frame("features/pairing/gone.py", "<lambda>", 5, ours=True),
    ]
    refused = [
        PAIR | {"file": r"C:\Users\fulano\x.py"},
        PAIR | {"file": "features/../x.py"},
        PAIR | {"file": "features/pairing/pair.pyx"},
        PAIR | {"function": "busca secreta"},
    ]
    fault = {"type": "TypeError", "causes": [], "frames": moved + refused}
    now = Trace.of(fault, "app", True)
    before = Trace.of(fault, "app", False)
    hidden = [HIDDEN] * len(refused)
    assert now == (fault | {"frames": [HIDDEN] * len(moved) + hidden}, 6)
    assert before == (fault | {"frames": moved + hidden}, len(refused))
    stuck = [{"name": "fulano", "stuck": True, "frames": moved + refused}]
    stall = Trace.of_stall(stuck, False)
    assert stall == ({"stacks": [moved + hidden]}, len(refused))


def test_a_stack_of_the_page_is_checked_by_its_form() -> None:
    frames = [
        frame("layouts/desk-top.css", "<anonymous>", 0, ours=True),
        frame("pieces/queue/piece.js", "onDrawing", 236, ours=True),
    ]
    causes: list[dict[str, Any]] = [{"type": "NotReady", "frames": []}]
    fault = {"type": "LoadError", "frames": frames, "causes": causes}
    assert Trace.of(fault, "screen", True) == (fault, 0)
    for secret in SECRETS:
        planted = [
            frame(secret, secret, 1, ours=True),
            frame("base.css", "busca secreta", 1, ours=True),
        ]
        unnamed = {"file": "base.css", "line": 1, "ours": True}
        kept = {"type": OTHER, "frames": [HIDDEN, unnamed], "causes": []}
        told = Trace.of(kept | {"type": secret, "frames": planted}, "screen", True)
        assert told == (kept, 3)


def test_a_stall_gives_the_stack_of_the_stuck_thread_alone() -> None:
    threads = [
        {"name": "fulano", "frames": [PAIR]},
        {"name": "fulano", "stuck": True, "frames": [LOADS, PAIR | {"line": 9999}]},
        {"name": "fulano", "frames": [PAIR]},
    ]
    assert Trace.of_stall(threads, True) == ({"stacks": [[LOADS, HIDDEN]]}, 3)


def test_a_stall_with_no_stuck_thread_gives_a_few_stacks_with_a_line_of_ours() -> None:
    of_libraries = [{"name": "fulano", "frames": [LOADS]}] * 2
    of_ours = [{"name": "fulano", "frames": [LOADS, PAIR]}] * 10
    told = Trace.of_stall(of_libraries + of_ours, True)
    assert told == ({"stacks": [[LOADS, PAIR]] * 8}, 4)
