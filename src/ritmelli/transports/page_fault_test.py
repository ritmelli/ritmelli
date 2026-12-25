import json
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Role
from ritmelli.transports import page_fault
from ritmelli.transports.page_fault import PageFaults

FILES = {
    "main.js": "await arrange();\nasync function arrange() {}\n",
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
def planted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    src = tmp_path / "src"
    for file, text in FILES.items():
        path = src / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    (src / "unreadable.js").mkdir()
    (src / "torn.js").write_bytes("←".encode()[:2])
    monkeypatch.setattr(page_fault, "ui_folder", lambda: tmp_path)
    return src


def body(*chain: tuple[str, list[str]], how: str = "error") -> bytes:
    told = [{"type": kind, "stack": stack} for kind, stack in chain]
    return json.dumps({"how": how, "chain": told}).encode()


def kept(sent: bytes, role: Role) -> dict[str, Any]:
    record = PageFaults().take(sent, role)
    assert record is not None
    return record


def frame(file: str, function: str, line: int) -> dict[str, Any]:
    return {"file": file, "function": function, "line": line, "ours": True}


def test_both_forms_of_stack_give_the_same_places_the_one_that_broke_last() -> None:
    chromium = [
        DRAW,
        f"    at Object.mount [as put] ({DECK}:3:3)",
        f"    at HTMLButtonElement.<anonymous> ({DECK}:4:1)",
        f"    at async arrange ({MAIN}:2:9)",
        f"    at async {MAIN}:1:14",
    ]
    others = [
        f"draw@{DECK}:2:22",
        f"mount/<@{DECK}:3:3",
        f"async*@{DECK}:4:1",
        f"EventListener.handleEvent*arrange@{MAIN}:2:9",
        f"@{MAIN}:1:14",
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
    assert [kept(each, Role.PHONE) for each in sent] == [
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
            f"arrange@{SRC}/pieces/../main.js:1:1",
        ]
        record = kept(body((secret, stack), (secret, stack)), Role.PUBLIC)
        frames = [frame("main.js", "<anonymous>", line) for line in (2, 1)]
        named = {"type": "Error", "frames": frames}
        assert record["fault"] == {**named, "causes": [named], "numbers": {}}


def test_an_error_whose_places_are_all_out_of_our_files_is_dropped(
    planted: Path,
) -> None:
    asked = {
        "a sheet that did not load": f"@{SRC}/base.css:0:0",
        "the empty line past the last, where an unclosed brace is told": f"@{MAIN}:3:1",
        "a file of ours gone from the disk": f"@{SRC}/gone.js:0:0",
        "a line past the end": f"@{MAIN}:4:1",
        "a file the app cannot open": f"@{SRC}/unreadable.js:1:1",
        "a file cut in the middle of a letter": f"@{SRC}/torn.js:1:1",
        "a file of an extension": "@chrome-extension://abc/a.js:0:0",
        "a script of an extension": "    at x (chrome-extension://abc/src/main.js:1:1)",
    }
    faults = PageFaults()
    sent = {
        name: body(("LoadError", [line]), how="load") for name, line in asked.items()
    }
    taken = [faults.take(each, Role.PC) for each in sent.values()]
    assert [each and each["fault"]["frames"] for each in taken] == [
        [frame("base.css", "<anonymous>", 0)],
        [frame("main.js", "<anonymous>", 3)],
        [],
        *[None] * 5,
    ]
    (planted / "main.js").write_text("\n\n\n", "utf-8")
    edited = faults.take(sent["a line past the end"], Role.PC)
    assert edited is not None
    assert edited["fault"]["frames"] == [frame("main.js", "<anonymous>", 4)]


def test_what_the_network_of_a_phone_can_cause_opens_no_report() -> None:
    asked = {
        "a line of code": body(("TypeError", [DRAW])),
        "a syntax error": body(("SyntaxError", []), how="rejection"),
        "the texts": body(("LoadError", [f"    at {MAIN}:1:14"])),
        "a module": body(("TypeError", [f"@{MAIN}:0:0"]), how="rejection"),
        "never ready": body(("NotReady", []), how="ready"),
        "a cancelled transition": body(("AbortError", [DRAW]), how="rejection"),
    }
    opened = [
        [name for name, sent in asked.items() if kept(sent, role)["opens"]]
        for role in (Role.PC, Role.PHONE, Role.PUBLIC)
    ]
    assert opened == [[*asked][:-1], [*asked][:2], [*asked][:2]]
    assert kept(asked["never ready"], Role.PC)["fault"]["type"] == "NotReady"


def test_the_faults_of_other_devices_leave_the_pc_its_room(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    monkeypatch.setattr(page_fault, "monotonic", lambda: now[0])
    faults, sent = PageFaults(), body(("TypeError", [DRAW]))
    crooked = [b"\xff", b"{", b"[1]", b"[" * 60000, body()]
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
    fault = kept(body(*[("TypeError", stack)] * 5), Role.PUBLIC)["fault"]
    frames, causes = fault["frames"], fault["causes"]
    assert (len(frames), frames[-1]["function"], len(causes)) == (49, "draw", 3)
    faults, start = PageFaults(), f"@{SRC}/"
    assert all(faults.take(sent, Role.PC) for _ in range(page_fault.MOST_AN_HOUR - 1))
    gone = [start.ljust(length - 8, "x") + ".css:0:0" for length in (501, 500)]
    sheets = [body(("LoadError", [line]), how="load") for line in gone]
    taken = [faults.take(each, Role.PC) for each in sheets]
    assert [each and each["fault"] for each in taken] == [
        None,
        {"type": "LoadError", "frames": [], "causes": [], "numbers": {}},
    ]
