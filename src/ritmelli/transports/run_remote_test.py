import errno
import json
import logging
import os
import re
import secrets
from contextlib import closing
from dataclasses import asdict
from http.client import HTTPConnection
from pathlib import Path

import pytest
from aiohttp import web

from ritmelli.features.pairing.state import PairingState
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import children
from ritmelli.storage import disk
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.events_test import EVENTS
from ritmelli.transports.http_local import REMOTE
from ritmelli.transports.http_local_test import Client, said, served
from ritmelli.transports.phone import by_address
from ritmelli.transports.phone_test import TWO, keyed
from ritmelli.transports.run_data_test import posted
from ritmelli.transports.run_test import cold, quiet


def test_each_start_gives_the_local_remote_a_fresh_token_only_in_the_data_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    base = tmp_path / "data"
    path = base / folder.NEW / "remote-token"
    monkeypatch.setattr(secrets, "DEFAULT_ENTROPY", 16)
    monkeypatch.setattr(folder, "base", lambda: base)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    caplog.set_level(logging.DEBUG)
    previous = "wrong"
    for _ in range(2):
        running = run.served(0)
        try:
            token = path.read_text("ascii")
            assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
            address = f"{run.HOST}:{running.port}"
            with closing(HTTPConnection(address, timeout=1)) as client:
                for wrong in (previous, "é"):
                    client.request("GET", EVENTS, headers={REMOTE: wrong})
                    with client.getresponse() as reply:
                        assert reply.status == 401
                        error = json.loads(reply.read())["error"]
                        assert error["key"] == "kernel.bad_token"
            for headers, role in (({REMOTE: token}, "remote"), ({}, "pc")):
                with closing(HTTPConnection(address, timeout=1)) as client:
                    client.request("GET", EVENTS, headers=headers)
                    with client.getresponse() as events:
                        assert events.readline() == b"event: caps\n"
                        caps = json.loads(events.readline().removeprefix(b"data: "))
                        assert caps["role"] == role
        finally:
            running.close()
        out, err = capsys.readouterr()
        assert token not in out + err + caplog.text
        previous = token


def test_the_token_rotates_even_if_a_reader_briefly_holds_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / folder.NEW
    data.mkdir()
    path = data / "remote-token"
    path.write_bytes(b"old")

    replace = os.replace
    seen: list[bytes] = []

    def busy_once(source: str, target: Path) -> None:
        seen.append(target.read_bytes())
        if len(seen) == 1:
            raise PermissionError
        replace(source, target)

    monkeypatch.setattr(os, "replace", busy_once)
    token = run.remote_token(data)
    assert seen == [b"old", b"old"]
    assert path.read_text("ascii") == token


@pytest.mark.parametrize(
    "error", [PermissionError(), OSError(errno.ENOSPC, "No space left on device")]
)
def test_a_token_that_cannot_be_saved_does_not_stop_the_start_nor_revive_the_old_one(
    error: OSError,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / folder.NEW
    data.mkdir()
    path = data / "remote-token"
    path.write_bytes(b"old")
    replace = os.replace

    def refused(source: str, target: Path) -> None:
        if target == path:
            raise error
        replace(source, target)

    def known(_size: int, /) -> str:
        return "known"

    monkeypatch.setattr(os, "replace", refused)
    monkeypatch.setattr(disk, "STEP", 0)
    monkeypatch.setattr(secrets, "token_urlsafe", known)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0)
    address = f"{run.HOST}:{running.port}"
    replies: list[int] = []
    try:
        for headers in ({}, {REMOTE: "old"}, {REMOTE: "known"}):
            with closing(HTTPConnection(address, timeout=1)) as client:
                client.request("GET", "/api/contract", headers=headers)
                with client.getresponse() as reply:
                    replies.append(reply.status)
    finally:
        running.close()
    err = capsys.readouterr().err
    assert replies == [200, 401, 200]
    assert path.read_bytes() == b"old"
    assert not list(data.glob("*.tmp"))
    told = "remote token not saved, no remote gets in until the next start"
    assert err == f"{told}: {error}\n"


def test_a_valid_remote_token_from_the_home_network_is_refused() -> None:
    keeper = Keeper(Registry({}, (PairingState,), {}), {}, State())
    role_of = by_address(keeper, "valid")

    def home(request: web.Request, /) -> Role:
        return role_of(request.clone(remote="192.0.2.5"))

    async def talk(client: Client) -> tuple[int, str]:
        return await said(client, "GET", "/api/contract", headers={REMOTE: "valid"})

    status, text = served((keeper, {}), home, talk)
    assert status == 401
    assert json.loads(text)["error"]["key"] == "kernel.bad_token"


def test_the_run_mode_notes_the_host_of_each_phone_until_the_pc_disconnects_the_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / folder.NEW / folder.LIBRARY
    library.mkdir(parents=True)
    saved = json.dumps({"version": 1, "phones": [asdict(each) for each in TWO]})
    (library / "phones.json").write_text(saved, "utf-8")
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0)
    running.hosts.update({f"pc:{running.port}", f"alone:{running.port}"})
    try:
        for source, name, key in (
            (run.HOST, "pc", "one"),
            ("127.0.0.2", run.HOST, "two"),
            ("127.0.0.2", run.HOST, "one"),
            ("127.0.0.2", "localhost", "one"),
            ("127.0.0.2", "localhost", "two"),
            ("127.0.0.2", "alone", "one"),
        ):
            headers = {"Host": f"{name}:{running.port}", **keyed(key)}
            opened = HTTPConnection(run.HOST, running.port, 1, (source, 0))
            with closing(opened) as client:
                client.request("GET", "/api/contract", headers=headers)
                assert client.getresponse().status == 200
        noted = [running.phone_hosts()]
        for phone in ("p1", "p2"):
            posted(f"{run.HOST}:{running.port}", "disconnect", {"id": phone})
            noted.append(running.phone_hosts())
            running.forget_host(f"localhost:{running.port}")
            noted.append(running.phone_hosts())
    finally:
        running.close()
    host, local, alone = (
        {f"{each}:{running.port}"} for each in (run.HOST, "localhost", "alone")
    )
    assert noted == [host | local | alone, host | local, host, set(), set()]
