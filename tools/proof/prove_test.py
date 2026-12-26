import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import prove
import pytest

TOOL = Path(__file__).with_name("prove.py")
FAKE = """
import json, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = json.loads(open(sys.argv[2]).read()) if sys.argv[1:] else {}
SENT = []
CONTRACT = {"commands": {
    "play": {"roles": ["pc", "phone"], "example": {}, "filled": True},
    "pause": {"roles": ["pc"], "example": None, "filled": False},
}}
STATUS = {("play", "pc"): 200, ("play", "phone"): 409, ("pause", "pc"): 501}


class Door(BaseHTTPRequestHandler):
    def answer(self, status, body):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/contract":
            return self.answer(200, json.dumps(CONTRACT).encode())
        seen = json.dumps({"state": {**STATE, "fake": {"sent": SENT}}})
        self.answer(200, f"event: state\\ndata: {seen}\\n\\n".encode())

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        name = self.path.rpartition("/")[2]
        remote = "X-Ritmelli-Remote" in self.headers
        role = "phone" if self.server is PHONE else "remote" if remote else "pc"
        status = STATUS.get((name, role), 403)
        SENT.extend([{"name": name, "role": role}] * (status == 200))
        time.sleep(status == 504)
        said = json.dumps({"ok": status == 200}).encode()
        self.answer(status, b"500 Internal Server Error" if status == 500 else said)


PC = ThreadingHTTPServer(("127.0.0.1", 0), Door)
PHONE = ThreadingHTTPServer(("127.0.0.1", 0), Door)
for server in (PC, PHONE):
    threading.Thread(target=server.serve_forever, daemon=True).start()
url = "http://127.0.0.1:{}".format
ports = {"pc": url(PC.server_port), "phone": url(PHONE.server_port), "remote": "t"}
more = {"public": ports["phone"], "hosted": ports["pc"]}
print(json.dumps({**ports, **more}), flush=True)
sys.stdin.read()
"""
GENERIC = [
    "PASS play example as pc",
    "PASS play example as phone",
    "PASS play refused as remote",
    "PASS pause shell answers 501 as pc",
]
GOOD = """
[seed.mix]
volume = 0.5

[[step]]
role = "pc"
command = "play"
args = {}
reply = {ok = true}

[[step]]
state = {"mix.volume" = 0.5, "fake.sent" = [{name = "play"}]}
"""
BROKEN = """
[[step]]
role = "phone"
command = "play"
args = {}
reply = {ok = true}

[[step]]
stat = {}
state = {"fake.sent" = [{name = "play"}]}

[[step]]
reply = {ok = true}
"""
HOSTED = """
[[step]]
role = "public"
command = "pause"
args = {}
reply = {status = 403}

[[step]]
role = "remote"
command = "pause"
args = {}
reply = {status = 403}

[[step]]
role = "hosted"
state = {"fake.sent" = []}

[[step]]
role = "remtoe"
stat = {}
state = {"fake.sent" = [{name = "play"}]}

[[step]]
role = []
reply = {ok = true}

[[step]]
state = {"fake.sent" = []}

[[step]]
role = "hosted"
command = "not sent"
args = {}

[[step]]
state = {"fake.sent" = []}
"""


def faked(tmp_path: Path, fake: str, name: str, script: str) -> list[str]:
    (tmp_path / "fake.py").write_text(fake, "utf-8")
    (tmp_path / "mix").mkdir()
    (tmp_path / "mix" / name).write_text(script, "utf-8")
    return ["--scripts", str(tmp_path), sys.executable, str(tmp_path / "fake.py")]


def spied(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[Any]]:
    started: list[subprocess.Popen[Any]] = []
    popen = subprocess.Popen

    def spy(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
        started.append(popen(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(subprocess, "Popen", spy)
    return started


@pytest.mark.timeout(5)
def test_every_check_passes_and_each_app_exits_by_itself_when_its_stdin_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started = spied(monkeypatch)
    assert prove.main(faked(tmp_path, FAKE, "play.proof.toml", GOOD)) == 0
    assert sorted(capsys.readouterr().out.splitlines()) == sorted(
        [*GENERIC, "PASS play.proof.toml step 1", "PASS play.proof.toml step 2"]
    )
    assert [app.returncode for app in started] == [0, 0]


@pytest.mark.timeout(5)
def test_a_reply_a_state_or_a_role_that_breaks_a_check_fails_its_line_and_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(prove, "READ_TIMEOUT", 0.3)
    fake = FAKE.replace(": 409,", ': 500, ("play", "remote"): 504,')
    argv = faked(tmp_path, fake, "broken.proof.toml", BROKEN)
    (tmp_path / "mix" / "hosted.proof.toml").write_text(HOSTED, "utf-8")
    assert prove.main(argv) == 1
    said = '{"text": "500 Internal Server Error"}'
    reply = '{"text": "500 Internal Server Error", "status": 500} does not match {"ok": true}'
    state = (
        'stat is not a key of a step; fake.sent [] does not match [{"name": "play"}]'
    )
    assert sorted(capsys.readouterr().out.splitlines()) == sorted(
        [
            GENERIC[0],
            f"FAIL play example as phone: 500 {said}",
            "FAIL every command: play refused as remote: timed out",
            f"FAIL broken.proof.toml step 1: the reply {reply}",
            f"FAIL broken.proof.toml step 2: {state}",
            "FAIL broken.proof.toml step 3: 'role'",
            "PASS hosted.proof.toml step 1",
            "PASS hosted.proof.toml step 2",
            "FAIL hosted.proof.toml step 3: 'hosted' is not a role of a step",
            "FAIL hosted.proof.toml step 4: stat is not a key of a step; 'remtoe' is not a role of a step",
            "FAIL hosted.proof.toml step 5: [] is not a role of a step",
            "PASS hosted.proof.toml step 6",
            "FAIL hosted.proof.toml step 7: 'hosted'",
        ]
    )


@pytest.mark.timeout(5)
def test_a_traceback_an_app_logs_goes_to_the_log_and_fails_the_checks_of_that_app(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    told = "Traceback (most recent call last):"
    read = "    def do_GET(self):\n"
    fake = FAKE.replace(read, f'{read}        print("{told}", file=sys.stderr)\n')
    assert prove.main(faked(tmp_path, fake, "play.proof.toml", GOOD)) == 1
    out, err = capfd.readouterr()
    assert sorted(out.splitlines()) == sorted(
        [
            *GENERIC,
            "PASS play.proof.toml step 1",
            "PASS play.proof.toml step 2",
            "FAIL every command: the app logged a traceback",
            "FAIL play.proof.toml: the app logged a traceback",
        ]
    )
    assert told in err


@pytest.mark.timeout(5)
def test_an_app_that_exits_before_it_prints_its_ports_fails_each_check_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "mix").mkdir()
    (tmp_path / "mix" / "play.proof.toml").write_text("", "utf-8")
    argv = [str(TOOL), "--scripts", str(tmp_path), sys.executable, "-c", "pass"]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert done.value.code == 1
    assert sorted(capsys.readouterr().out.splitlines()) == [
        "FAIL every command: the app exited before it printed its ports",
        "FAIL play.proof.toml: the app exited before it printed its ports",
    ]


@pytest.mark.timeout(5)
def test_an_app_that_stays_open_with_no_ports_fails_at_the_timeout_and_is_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(prove, "START_TIMEOUT", 0.2)
    monkeypatch.setattr(prove, "STOP_TIMEOUT", 0.2)
    monkeypatch.chdir(tmp_path)
    started = spied(monkeypatch)
    assert prove.main([sys.executable, "-c", "import time; time.sleep(30)"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL src/ritmelli/features: not a folder",
        "FAIL every command: the app printed no ports in 0.2 s",
    ]
    assert started[0].returncode not in (None, 0)


@pytest.mark.timeout(5)
def test_a_line_shows_before_a_run_stopped_in_the_next_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[list[str]] = [[]]

    def nothing(app: list[str]) -> list[str]:
        return []

    def step(ports: dict[str, str], step: dict[str, Any]) -> list[str]:
        if not answers:
            raise KeyboardInterrupt
        return answers.pop()

    monkeypatch.setattr(prove, "_every_command", nothing)
    monkeypatch.setattr(prove, "_step", step)
    argv = faked(tmp_path, FAKE, "play.proof.toml", GOOD)
    shown = tmp_path / "shown"
    with shown.open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", out)
        with pytest.raises(KeyboardInterrupt):
            prove.main(argv)
        assert shown.read_text("utf-8") == "PASS play.proof.toml step 1\n"
