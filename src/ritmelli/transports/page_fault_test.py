import json
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Role
from ritmelli.transports import page_fault
from ritmelli.transports.page_fault import PageFaults

FILES = {
    "main.js": "const code = ask();\nasync function arrange() {}\n",
    "pieces/deck/piece.js": (
        "async function mount() {\n"
        '  const draw = () => cover({ crossOrigin: "anonymous" });\n'
        "  draw();\n"
        "}\n"
    ),
    "base.css": 'summary::before { content: "←"; }\n',
}
SRC = "http://192.168.0.7:8799/t/ritmelli/src"
MAIN = f"{SRC}/main.js"
DECK = f"{SRC}/pieces/deck/piece.js"
DRAW = f"    at draw ({DECK}:2:22)"
SECRETS = (
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    r"C:\Users\fulano\Music\Nome Secreto.m4a",
    "tok_segredo",
    "pair=123456",
    "192.168.0.7",
)


@pytest.fixture(autouse=True)
def planted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for file, text in FILES.items():
        path = tmp_path / "src" / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    (tmp_path / "src" / "unreadable.js").mkdir()
    monkeypatch.setattr(page_fault, "ui_folder", lambda: tmp_path)


def body(*chain: tuple[str, list[str]], how: str = "error") -> bytes:
    told = [{"type": kind, "stack": stack} for kind, stack in chain]
    return json.dumps({"how": how, "chain": told}).encode()


def opens(sent: bytes, role: Role) -> bool:
    record = PageFaults().take(sent, role)
    assert record is not None
    return record["opens"]


def frame(file: str, function: str, line: int) -> dict[str, Any]:
    return {"file": file, "function": function, "line": line, "ours": True}


def test_both_forms_of_stack_give_the_same_places_the_one_that_broke_last() -> None:
    chromium = [
        DRAW,
        f"    at Object.mount [as put] ({DECK}:3:3)",
        "    at Array.forEach (<anonymous>)",
        f"    at HTMLButtonElement.<anonymous> ({DECK}:4:1)",
        f"    at async arrange ({MAIN}:2:9)",
        f"    at async {MAIN}:1:14",
    ]
    others = [
        f"draw@{DECK}:2:22",
        f"mount/<@{DECK}:3:3",
        f"async*@{DECK}:4:1",
        f"EventListener.handleEvent*arrange@{MAIN}:2:9",
        f"module code@{MAIN}:1:14",
    ]
    draw = frame("pieces/deck/piece.js", "draw", 2)
    frames = [
        frame("main.js", "<anonymous>", 1),
        frame("main.js", "arrange", 2),
        frame("pieces/deck/piece.js", "<anonymous>", 4),
        frame("pieces/deck/piece.js", "mount", 3),
        draw,
    ]
    cause = "TypeError", [DRAW]
    sent = [body(("RangeError", stack), cause) for stack in (chromium, others)]
    assert [PageFaults().take(each, Role.PHONE) for each in sent] == [
        {
            "kind": "fault",
            "opens": True,
            "where": "phone.error",
            "fault": {
                "type": "RangeError",
                "frames": frames,
                "causes": [{"type": "TypeError", "frames": [draw]}],
                "numbers": {},
            },
        }
    ] * 2


def test_no_text_of_the_request_reaches_the_record() -> None:
    for secret in SECRETS:
        stack = [
            f"{secret}@{MAIN}:1:1",
            f"    at {secret} ({MAIN}:2:1)",
            f"arrange@{SRC}/{secret}.js:1:1",
            f"arrange@{MAIN}?{secret}:1:1",
        ]
        kept = PageFaults().take(body((secret, stack), (secret, stack)), Role.PUBLIC)
        frames = [frame("main.js", "<anonymous>", line) for line in (2, 1)]
        named = {"type": "Error", "frames": frames}
        assert kept is not None
        assert kept["fault"] == {**named, "causes": [named], "numbers": {}}


def test_an_error_with_no_place_in_our_files_is_dropped() -> None:
    asked = {
        "the empty line past the last, where an unclosed brace is told": f"@{MAIN}:3:1",
        "a file of ours gone from the disk": f"@{SRC}/gone.js:0:0",
        "a line past the end": f"@{MAIN}:4:1",
        "a line of a file that is not there": f"@{SRC}/gone.js:1:1",
        "a line of a file the app cannot read": f"@{SRC}/unreadable.js:1:1",
        "a file of an extension": "@chrome-extension://abc/a.js:0:0",
        "a script of an extension": "    at x (chrome-extension://abc/a.js:1:1)",
    }
    taken = {
        name: PageFaults().take(body(("LoadError", [line]), how="load"), Role.PC)
        for name, line in asked.items()
    }
    last, gone, *dropped = taken.values()
    assert last is not None
    assert gone is not None
    assert last["fault"]["frames"] == [frame("main.js", "<anonymous>", 3)]
    assert gone["fault"]["frames"] == []
    assert dropped == [None] * 5


def test_what_the_network_of_a_phone_can_cause_opens_no_report() -> None:
    asked = {
        "a line of code": body(("TypeError", [DRAW])),
        "a syntax error": body(("SyntaxError", []), how="rejection"),
        "a sheet": body(("LoadError", [f"@{SRC}/base.css:0:0"]), how="load"),
        "the texts": body(("LoadError", [f"    at {MAIN}:1:14"])),
        "a module": body(("TypeError", [f"@{MAIN}:0:0"]), how="rejection"),
        "never ready": body(("NotReady", []), how="ready"),
        "a cancelled transition": body(("AbortError", [DRAW]), how="rejection"),
    }
    opened = [
        [name for name, sent in asked.items() if opens(sent, role)]
        for role in (Role.PC, Role.PHONE, Role.PUBLIC)
    ]
    assert opened == [[*asked][:-1], [*asked][:2], [*asked][:2]]


def test_the_faults_of_other_devices_leave_the_pc_its_room(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    monkeypatch.setattr(page_fault, "monotonic", lambda: now[0])
    faults, sent = PageFaults(), body(("TypeError", [DRAW]))
    crooked = [b"", b"\xff", b"{", b"[1]", b"{}", b"[" * 60000, body()]
    crooked.append(body(("TypeError", [DRAW]), how="told"))
    assert not any(faults.take(each, Role.PUBLIC) for each in crooked)
    assert faults.take(sent, Role.PUBLIC)
    now[0] = 10.0
    others = [faults.take(sent, role) for role in (Role.PUBLIC, Role.PHONE) * 100]
    assert sum(map(bool, others)) == 59
    assert faults.take(sent, Role.PC)
    now[0] = 3600.0
    assert [bool(faults.take(sent, Role.PHONE)) for _ in range(2)] == [True, False]


def test_a_body_a_line_and_a_stack_longer_than_a_page_sends_are_not_read() -> None:
    sent, place = body(("TypeError", [DRAW])), f"@{MAIN}:1:1"
    padded = [PageFaults().take(sent.ljust(n), Role.PUBLIC) for n in (65536, 65537)]
    assert [bool(each) for each in padded] == [True, False]
    lines = [place.rjust(length, "x") for length in (500, 501)]
    stack = [DRAW, *lines, *[place] * 99]
    kept = PageFaults().take(body(*[("TypeError", stack)] * 5), Role.PUBLIC)
    assert kept is not None
    frames, causes = kept["fault"]["frames"], kept["fault"]["causes"]
    assert (len(frames), frames[-1]["function"], len(causes)) == (49, "draw", 3)
