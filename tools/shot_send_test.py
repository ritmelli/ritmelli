import asyncio
import json
import subprocess
from pathlib import Path

import pytest
import shot
import shot_test
from shot_test import (
    FITS,
    LANGUAGE,
    MISSING,
    NO_MISSING,
    READY,
    evaluated,
    options,
    shoot,
    started,
)

SERVED = """import http.server, json, sys, threading
class Heard(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        token = self.headers.get("X-Ritmelli-Remote", "no token")
        told = f"{self.path} {body.decode()} {token} {len(self.headers.get('X-Ritmelli-Id', ''))}\\n"
        with open(sys.argv[-1] + ".sent", "a") as sent:
            sent.write(told)
        self.send_response(200)
        self.end_headers()
here = http.server.HTTPServer(("127.0.0.1", 0), Heard)
threading.Thread(target=here.serve_forever, daemon=True).start()
phone = f"http://127.0.0.1:{here.server_port}"
ports = {"pc": phone + "/pc", "phone": phone, "hosted": phone, "remote": "token"}
print(json.dumps(ports), flush=True)
sys.stdin.read()"""
PHONE = {
    READY: True,
    FITS: {"width": 390, "height": 844, "past": "", "top": "", "cut": ""},
    MISSING: NO_MISSING,
}
SAID = """PASS browser
PASS ready
PASS --send phone volume {"level": 0.5}
PASS --send remote skip {}
PASS --offline
PASS fits 390x844
PASS texts
"""
NOTICE = "#notice=Downloading to the shelf."
REFUSED = """tools/shot.py: no --seed
tools/shot.py: unknown option --theme
tools/shot.py: no --seed, no --role, no --size
tools/shot.py: unknown option --seed=seed.json
tools/shot.py: no value for --seed
tools/shot.py: no value for --seed
"""
TEXTS_MODULE = (Path(__file__).parents[1] / "ui" / "src" / "texts.js").as_uri()
CHECK_TEXTS = """const [textsUrl, track, missingCode] = process.argv.slice(1);
Object.defineProperty(globalThis, "navigator", { value: { languages: ["en-US"] }, configurable: true });
globalThis.fetch = async () => ({
  json: async () => ({
    "effect.robo.name": "Robot",
    "bar.effect_on": "Effect on: {name}",
    "known.same": "known.same",
  }),
});
const make = (attrs) => ({ getAttribute: (name) => attrs[name] ?? null });
let nodes = [];
const list = { [Symbol.iterator]: () => nodes[Symbol.iterator]() };
globalThis.document = {
  documentElement: {},
  body: {},
  querySelectorAll: (selector) => (selector === "body, body *" ? list : null),
};
const app = await import(`${textsUrl}?mode=app`);
const appOut = [app.t("effect.robo.name"), app.t("effect.none.name")];
eval(track);
const tested = await import(`${textsUrl}?mode=test`);
const same = tested.t("known.same");
tested.t("effect.robo.short");
const ariaMissing = tested.t("bar.effect_on", { name: tested.t("effect.none.name") });
const textMissing = tested.t("bar.hidden_text");
const titleMissing = tested.t("deck.missing_title");
const valueMissing = tested.t("deck.missing_value");
document.body.textContent = `${same} ${textMissing}`;
nodes = [make({ "aria-label": ariaMissing }), make({ title: titleMissing }), make({ "aria-valuetext": valueMissing })];
const found = eval(missingCode);
console.log(JSON.stringify({ appOut, found }));
"""


@pytest.mark.timeout(10)
def test_send_posts_the_command_with_its_body_to_the_port_of_its_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shot_test, "MOCK", SERVED)
    phone = ["--send", "phone", "volume", '{"level": 0.5}']
    remote = ["--send", "remote", "skip", "{}"]
    page = ["--offline", "--role", "hosted", "--lang", "pt-BR"]
    argv = options(tmp_path, "390x844") + phone + remote + page
    code, _, asked = shoot(monkeypatch, PHONE, argv, None)
    assert (code, capsys.readouterr().out) == (0, SAID)
    posted = (tmp_path / "seed.json.sent").read_text("utf-8")
    assert posted.splitlines() == [
        '/api/command/volume {"level": 0.5} no token 0',
        "/pc/api/command/skip {} token 32",
    ]
    assert asked[3:5] == [
        ("Emulation.setScrollbarsHidden", {"hidden": True}, "s"),
        (LANGUAGE, {"userAgent": "", "acceptLanguage": "pt-BR"}, "s"),
    ]


@pytest.mark.timeout(10)
def test_a_shot_with_no_out_runs_its_steps_and_writes_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = shot.called(shot.SEEN, "#notice", "Downloading to the shelf.")
    answers = PHONE | {shot.LATER.format(seen): True}
    argv = [*options(tmp_path, "390x844")[:-2], "--expect", NOTICE]
    code, _, asked = shoot(monkeypatch, answers, argv, None)
    said = (
        f"PASS browser\nPASS ready\nPASS --expect {NOTICE}\n"
        "PASS fits 390x844\nPASS texts\n"
    )
    assert (code, capsys.readouterr().out) == (0, said)
    assert asked[-1] == evaluated(MISSING)


@pytest.mark.timeout(5)
def test_a_missing_option_or_an_unknown_one_exits_with_2_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made = started(monkeypatch, "pass", None)
    given = options(tmp_path, "1366x768")
    rest = given[2:]
    seeds = [["--seed=seed.json", *rest], ["--seed", *rest], [*rest, "--seed"]]
    argvs = [[*rest, "--expect", "#search"], [*given, "--theme"], [], *seeds]
    codes = [asyncio.run(shot.shoot(argv)) for argv in argvs]
    said = capsys.readouterr()
    assert (codes, said.out, said.err, made) == ([2] * 6, "", REFUSED, [])


@pytest.mark.timeout(10)
def test_a_missing_text_on_the_page_or_an_unreadable_list_fails_the_shot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = options(tmp_path, "390x844")[:-2]
    named = PHONE | {MISSING: ["effect.none.name", "deck.status.bad"]}
    with monkeypatch.context() as patch:
        first = shoot(patch, named, argv, None)[0]
    first_out = capsys.readouterr().out
    with monkeypatch.context() as patch:
        second = shoot(patch, PHONE | {MISSING: None}, argv, None)[0]
    second_out = capsys.readouterr().out
    head = "PASS browser\nPASS ready\nPASS fits 390x844\n"
    both = f"{head}FAIL texts: effect.none.name, deck.status.bad\n"
    assert (first, first_out) == (1, both)
    assert (second, second_out) == (1, f"{head}FAIL texts\n")


@pytest.mark.timeout(5)
def test_texts_notes_missing_keys_only_when_tracked_and_flags_text_aria_and_title() -> (
    None
):
    node = [
        "node",
        "--input-type=module",
        "-e",
        CHECK_TEXTS,
        TEXTS_MODULE,
        shot.TRACK,
        MISSING,
    ]
    ran = subprocess.run(node, capture_output=True, encoding="utf-8", check=True)
    seen = json.loads(ran.stdout)
    assert seen == {
        "appOut": ["Robot", "effect.none.name"],
        "found": [
            "effect.none.name",
            "bar.hidden_text",
            "deck.missing_title",
            "deck.missing_value",
        ],
    }
