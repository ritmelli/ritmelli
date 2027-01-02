import subprocess
from pathlib import Path
from typing import Any, cast

import prove
import pytest
from prove_test import faked, spied

FAKE = """
import json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ARGS = dict(zip(sys.argv[1::2], sys.argv[2::2]))
SAVED = [Path(ARGS["--data"], "sent.json")] if "--data" in ARGS else []
SENT = [name for saved in SAVED if saved.exists() for name in json.loads(saved.read_text("utf-8"))]


class Door(BaseHTTPRequestHandler):
    def answer(self, body):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path == "/api/contract":
            return self.answer('{"commands": {}}')
        seen = json.dumps({"state": {"fake": {"sent": SENT, "seeded": "--seed" in ARGS}}})
        self.answer(f"event: state\\ndata: {seen}\\n\\n")

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        SENT.append(self.path.rpartition("/")[2])
        self.answer('{"ok": true}')


PC = ThreadingHTTPServer(("127.0.0.1", 0), Door)
threading.Thread(target=PC.serve_forever, daemon=True).start()
print(json.dumps({"pc": f"http://127.0.0.1:{PC.server_port}", "remote": "t"}), flush=True)
sys.stdin.read()
for saved in SAVED:
    saved.parent.mkdir(exist_ok=True)
    saved.write_text(json.dumps(SENT))
sys.exit(0)
"""
RESTART = """
[[step]]
role = "pc"
command = "play"
args = {}

[[step]]
restart = true

[[step]]
state = {"fake.sent" = ["play"], "fake.seeded" = false}
"""
MIXED = """
[[step]]
restart = false

[[step]]
restart = 1

[[step]]
restart = true
command = "play"
"""
PASSED = "PASS play.proof.toml step"
CRASHED = """if SAVED:
    print("Traceback (most recent call last):", file=sys.stderr)
    print("Traceback (most recent call last):", file=sys.stderr)
sys.exit(1)"""


def cleaned(started: list[subprocess.Popen[Any]]) -> bool:
    commands = [cast(list[str], app.args) for app in started]
    first = next(command for command in commands if "--data" in command)
    data, seed = (Path(first[first.index(flag) + 1]) for flag in ("--data", "--seed"))
    return data.parent == seed.parent and not seed.parent.exists()


@pytest.mark.timeout(10)
def test_a_restart_brings_the_app_back_with_no_seed_on_the_same_data_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started = spied(monkeypatch)
    assert prove.main(faked(tmp_path, FAKE, "play.proof.toml", RESTART)) == 0
    assert capsys.readouterr().out.splitlines() == [f"{PASSED} {n}" for n in (1, 2, 3)]
    assert cleaned(started)


@pytest.mark.timeout(10)
def test_an_app_that_leaves_the_data_folder_unread_fails_the_step_after_the_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started = spied(monkeypatch)
    blind = FAKE.replace('"--data" in ARGS', "False")
    assert prove.main(faked(tmp_path, blind, "play.proof.toml", RESTART)) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"{PASSED} 1",
        f"{PASSED} 2",
        'FAIL play.proof.toml step 3: fake.sent [] does not match ["play"]',
    ]
    assert cleaned(started)


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    ("failing", "stop", "after"),
    [
        (
            FAKE.replace("sys.exit(0)", CRASHED),
            prove.STOP_TIMEOUT,
            [
                "FAIL every command: the app exited with 1",
                "FAIL play.proof.toml step 2: the app exited with 1",
                f"{PASSED} 3",
                *["FAIL play.proof.toml: the app logged a traceback"] * 4,
            ],
        ),
        (
            FAKE.replace(
                "sys.stdin.read()\n", "sys.stdin.read()\nthreading.Event().wait(30)\n"
            ),
            0.2,
            [
                "FAIL every command: the app did not exit in 0.2 s",
                "FAIL play.proof.toml step 2: the app did not exit in 0.2 s",
                'FAIL play.proof.toml step 3: fake.sent [] does not match ["play"]',
            ],
        ),
    ],
)
def test_an_app_that_exits_with_1_after_two_tracebacks_or_stays_open_fails_the_restart(
    failing: str,
    stop: float,
    after: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(prove, "STOP_TIMEOUT", stop)
    monkeypatch.chdir(tmp_path)
    assert prove.main(faked(tmp_path, failing, "play.proof.toml", RESTART)) == 1
    lines = capsys.readouterr().out.splitlines()
    assert sorted(lines) == sorted([f"{PASSED} 1", *after])


@pytest.mark.timeout(5)
def test_a_restart_of_another_value_or_with_another_key_fails_and_adds_no_data_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started = spied(monkeypatch)
    own = "restart is a step of its own: restart = true"
    assert prove.main(faked(tmp_path, FAKE, "play.proof.toml", MIXED)) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"FAIL play.proof.toml step {n}: {own}" for n in (1, 2, 3)
    ]
    flags = [flag for app in started for flag in cast(list[str], app.args)]
    assert [flag for flag in flags if flag.startswith("--")] == ["--seed"]
