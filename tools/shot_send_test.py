import asyncio
from pathlib import Path

import pytest
import shot
import shot_test
from shot_test import FITS, READY, evaluated, options, shoot, started

SERVED = """import http.server, json, sys, threading
class Heard(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with open(sys.argv[-1] + ".sent", "ab") as sent:
            sent.write(self.path.encode() + b" " + body + b"\\n")
        self.send_response(200)
        self.end_headers()
here = http.server.HTTPServer(("127.0.0.1", 0), Heard)
threading.Thread(target=here.serve_forever, daemon=True).start()
phone = f"http://127.0.0.1:{here.server_port}"
print(json.dumps({"pc": "http://127.0.0.1:1", "phone": phone}), flush=True)
sys.stdin.read()"""
PHONE = {READY: True, FITS: {"width": 390, "height": 844, "past": "", "top": ""}}
SAID = """PASS browser
PASS ready
PASS --send phone volume {"level": 0.5}
PASS --offline
PASS fits 390x844
"""
NOTICE = "#notice=Downloading to the shelf."
REFUSED = """tools/shot.py: no --seed
tools/shot.py: unknown option --lang=pt-BR
tools/shot.py: no --seed, no --role, no --size
tools/shot.py: unknown option --seed=seed.json
tools/shot.py: no value for --seed
tools/shot.py: no value for --seed
"""


@pytest.mark.timeout(10)
def test_send_posts_the_command_with_its_body_to_the_port_of_its_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shot_test, "MOCK", SERVED)
    steps = ["--send", "phone", "volume", '{"level": 0.5}', "--offline"]
    argv = options(tmp_path, "390x844") + steps
    code, _, _ = shoot(monkeypatch, PHONE, argv, None)
    assert (code, capsys.readouterr().out) == (0, SAID)
    posted = (tmp_path / "seed.json.sent").read_text("utf-8")
    assert posted == '/api/command/volume {"level": 0.5}\n'


@pytest.mark.timeout(10)
def test_a_shot_with_no_out_runs_its_steps_and_writes_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = shot.called(shot.SEEN, "#notice", "Downloading to the shelf.")
    answers = PHONE | {shot.LATER.format(seen): True}
    argv = [*options(tmp_path, "390x844")[:-2], "--expect", NOTICE]
    code, _, asked = shoot(monkeypatch, answers, argv, None)
    said = f"PASS browser\nPASS ready\nPASS --expect {NOTICE}\nPASS fits 390x844\n"
    assert (code, capsys.readouterr().out) == (0, said)
    assert asked[-1] == evaluated(FITS)


@pytest.mark.timeout(5)
def test_a_missing_option_or_an_unknown_one_exits_with_2_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made = started(monkeypatch, "pass", None)
    given = options(tmp_path, "1366x768")
    rest = given[2:]
    seeds = [["--seed=seed.json", *rest], ["--seed", *rest], [*rest, "--seed"]]
    argvs = [[*rest, "--expect", "#search"], [*given, "--lang=pt-BR"], [], *seeds]
    codes = [asyncio.run(shot.shoot(argv)) for argv in argvs]
    said = capsys.readouterr()
    assert (codes, said.out, said.err, made) == ([2] * 6, "", REFUSED, [])
