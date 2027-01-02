import io
import json
import shutil
import sys
import threading
from http.client import HTTPConnection, HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.diagnostics.journal import FILE
from ritmelli.features.pairing.ops.hashed import hashed
from ritmelli.features.voice.ops.options import options
from ritmelli.storage.legacy import folder
from ritmelli.transports import mock
from ritmelli.transports.http_local import COOKIE, REMOTE
from ritmelli.transports.screen import PAGE

if sys.platform == "win32":
    from _winapi import CreateJunction

ONE = {"qid": "q1", "ref": "mock:one", "title": "One"}
FIXTURE = Path(folder.__file__).with_name("fixtures") / "v0.4.1"
NOTE = (
    "setting mix.gone: no slice has this field."
    " It is left out of the state, and the file keeps it."
)


def sent(
    connection: HTTPConnection, name: str, args: dict[str, Any], headers: dict[str, str]
) -> Any:
    connection.request("POST", f"/api/command/{name}", json.dumps(args), headers)
    return json.loads(connection.getresponse().read())["data"]


def asked(address: str, method: str, path: str, **given: Any) -> HTTPResponse:
    connection = HTTPConnection(address, timeout=1)
    connection.request(method, path, **given)
    return connection.getresponse()


def role_heard(events: HTTPResponse, /) -> str:
    events.readline()
    return json.loads(events.readline().removeprefix(b"data: "))["role"]


def first_state(address: str, /) -> Any:
    events = asked(address, "GET", "/api/events")
    lines = [events.readline() for _ in range(5)]
    return json.loads(lines[-1].removeprefix(b"data: "))["state"]


def link(path: Path, target: Path, /) -> None:
    if sys.platform == "win32":
        CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target)


def test_each_port_answers_its_role_from_memory_and_closes_when_stdin_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"queue": {"items": [ONE]}}), "utf-8")
    pipe = io.BytesIO()
    talked: dict[str, Any] = {}

    def talk() -> str:
        ports = json.loads(pipe.getvalue())
        phone = HTTPConnection(ports["phone"].removeprefix("http://"), timeout=1)
        pc = HTTPConnection(ports["pc"].removeprefix("http://"), timeout=1)
        sent(phone, "search", {"text": "one"}, {})
        talked["skip"] = sent(pc, "skip", {}, {REMOTE: ports["remote"]})
        hosted = ports["hosted"].removeprefix("http://")
        paths = (PAGE, f"{PAGE}mock/src/main.js", f"{PAGE}gone", "/api/contract")
        talked["hosted"] = [asked(hosted, "GET", path) for path in paths]
        talked["page"] = talked["hosted"][0].read()
        each = [ports[name][7:] for name in ("pc", "phone", "public", "hosted")]
        talked["passes"] = [asked(one, "POST", "/link/pass").read() for one in each]
        talked["on"] = [asked(at, "POST", "/link/api/command/back") for at in each]
        talked["link"] = ports["link"].removeprefix(ports["pc"])
        talked["open"] = phone
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main(["--seed", str(seed)]) == 0
    assert talked["skip"] == {"ref": "mock:one", "title": "One"}
    page, script, *gone = talked["hosted"]
    kinds = [each.getheader("Content-Type") for each in (page, script)]
    assert kinds == ["text/html", "text/javascript"]
    assert page.getheader("Content-Security-Policy") == (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"
    )
    assert b'<meta name="ritmelli-link" content="/link/">' in talked["page"]
    assert [each.status for each in (page, script, *gone)] == [200, 200, 404, 404]
    assert talked["passes"] == [b'{"pass": "mock-%d"}' % n for n in (1, 2, 3, 4)]
    assert [each.status for each in talked["on"]] == [200] * 4
    assert talked["link"] == "/link"
    assert talked["open"].sock.recv(1) == b""


def test_with_no_seed_stdin_closed_at_once_exits_0_and_leaves_no_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = threading.enumerate()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda: ""))
    assert mock.main([]) == 0
    left = [each for each in threading.enumerate() if each not in before]
    for thread in left:
        thread.join(1)
    assert [each for each in left if each.is_alive()] == []


def test_a_wrong_argument_or_a_bad_seed_exits_with_2_and_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seeds = [
        '{"nope": {}}',
        json.dumps({"queue": {"items": [{"qid": "q1"}]}}),
        "[]",
        '{"queue": []}',
    ]
    files = [tmp_path / f"{n}.json" for n in range(len(seeds))]
    for file, text in zip(files, seeds, strict=True):
        file.write_text(text, "utf-8")
    codes = [mock.main(["--seed", str(file)]) for file in files]
    assert [*codes, mock.main(["--seed"])] == [2, 2, 2, 2, 2]
    assert capsys.readouterr().err.splitlines() == [
        "bad seed: no feature named nope has a slice",
        "bad seed: queue: The argument items.ref is missing.",
        "bad seed: it is not a JSON object",
        "bad seed: queue: it is not a JSON object",
    ]


def test_the_public_port_pairs_a_phone_and_then_knows_it_by_its_cookie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"pairing": {"code": "123456"}}), "utf-8")
    pipe = io.BytesIO()
    talked: list[Any] = []

    def talk() -> str:
        public = json.loads(pipe.getvalue())["public"].removeprefix("http://")
        for code in ("000000", "123456"):
            body = json.dumps({"code": code})
            reply = asked(public, "POST", "/api/command/pair", body=body)
            talked.append((reply.status, reply.getheader("Set-Cookie"), reply.read()))
        key = talked[-1][1].split(";")[0].removeprefix(f"{COOKIE}=")
        headers = {"Cookie": f"{COOKIE}={key}"}
        events = asked(public, "GET", "/api/events", headers=headers)
        talked.append((role_heard(events), events.getheader("Set-Cookie")))
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main(["--seed", str(seed)]) == 0
    refused, paired, known = talked
    cookie = paired[1]
    key, attributes = cookie.removeprefix(f"{COOKIE}=").split("; ", 1)
    assert (refused[:2], paired[0]) == ((409, None), 200)
    assert json.loads(paired[2])["data"] == {"id": hashed(key)[:8]}
    assert attributes == "HttpOnly; Max-Age=34560000; Path=/; SameSite=Strict"
    assert known == ("phone", cookie)


def test_data_opens_the_folder_of_the_base_under_the_seed_and_starts_again_with_its_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    base, seed = tmp_path / "base", tmp_path / "seed.json"
    shutil.copytree(FIXTURE, base)
    settings = base / "Vitrola" / "library" / "settings.json"
    settings.write_text('{"version": 1, "values": {"mix.gone": 1}}', "utf-8")
    given = {"queue": {"items": [ONE]}, "mix": {"volume": 0.2}}
    seed.write_text(json.dumps(given), "utf-8")
    monkeypatch.setattr(folder, "base", lambda: tmp_path / "local")
    pipe = io.BytesIO()
    seen: list[Any] = []

    def talk() -> str:
        pc = json.loads(pipe.getvalue().splitlines()[-1])["pc"].removeprefix("http://")
        seen.append(first_state(pc))
        if len(seen) == 1:
            connection = HTTPConnection(pc, timeout=1)
            sent(connection, "skip", {}, {})
            sent(connection, "volume", {"level": 0.3}, {})
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    data = ["--data", str(base)]
    assert [mock.main(["--seed", str(seed), *data]), mock.main(data)] == [0, 0]
    first, again = seen
    shelf = [each["id"] for each in first["library"]["shelf"]]
    assert shelf == ["fixture0001", "fixture0002"]
    assert [first["mix"]["volume"], again["mix"]["volume"]] == [0.2, 0.3]
    assert len(first["voice"]["effects"]) == len(options())
    assert capsys.readouterr().err.splitlines() == [NOTE, NOTE]


def test_data_that_is_or_leads_into_the_folder_of_this_pc_exits_with_2_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    local, draft = tmp_path / "local", tmp_path / "draft"
    logs = local / "Ritmelli" / "logs"
    logs.mkdir(parents=True)
    (logs / FILE).write_text("{}\n", "utf-8")
    (draft / "Ritmelli").mkdir(parents=True)
    link(draft / "Ritmelli" / "logs", logs)
    before = {p: p.is_file() and p.read_bytes() for p in local.rglob("*")}
    monkeypatch.setattr(folder, "base", lambda: local)
    assert [mock.main(["--data", str(base)]) for base in (local, draft)] == [2, 2]
    assert {p: p.is_file() and p.read_bytes() for p in local.rglob("*")} == before
    assert capsys.readouterr().err.splitlines() == [
        f"--data {base}: {base / 'Ritmelli'} is or leads into the data folder of"
        " this PC, which --mock never opens"
        for base in (local, draft)
    ]
