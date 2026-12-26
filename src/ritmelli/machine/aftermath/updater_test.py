import hashlib
import io
import json
import os
import socket
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.aftermath.start_test import opened, state
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.update import client, run_state
from ritmelli.update.client_test import Served, publish, run


def caused(*types: str, **numbers: int) -> bytes:
    """The state after a round that failed with the first type, caused by the others.
    A plain OSError here is always the one that the download raises."""
    first, *causes = [{"type": each, "frames": list[object]()} for each in types]
    fault: dict[str, object] = {**first, "causes": causes, "numbers": numbers}
    where = "download" if "OSError" in types else "check"
    told = {"kind": "fault", "opens": True, "where": where, "fault": fault}
    return json.dumps({"estado": "parado", "erro": "x", "fault": told}).encode()


def left(folder: Path, reached: int, *refused: OSError) -> bytes:
    """What a real round leaves on a PC whose network falls after it reached the server
    so many times, and that refuses the first swaps of the state."""
    down = [socket.gaierror(11001, "x")] * 5
    reaches = mock.Mock(wraps=socket.create_connection)
    reaches.side_effect = [*[mock.DEFAULT] * reached, *down]
    swaps = mock.Mock(wraps=os.replace, side_effect=[*refused, *[mock.DEFAULT] * 5])
    publish()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket, "create_connection", reaches)
        patch.setattr(os, "replace", swaps)
        patch.setattr(client.time, "sleep", mock.Mock())
        run(folder)
    return (folder / run_state.NAME).read_bytes()


def test_each_round_that_failed_is_told_once_also_when_the_app_opens_again(
    tmp_path: Path, recorded: Told
) -> None:
    text = " ".join([*SECRETS, "Áudio"])
    first = state(tmp_path, LookupError(text), nova={"notas": SECRETS}, log=text)
    before = first.replace(json.loads(first)["quando"].encode(), b"before")
    second, well = caused("KeyError"), b'{"estado": "pronta"}'
    offline = caused("URLError", "gaierror")
    states = [None, offline, offline, well, before, None, before]
    opened(tmp_path, *states, first, second)
    told = [(each["process"], each["where"], each["opens"]) for each in recorded[::2]]
    once = [("updater", "round", True), ("updater", "check", True)]
    assert told == [("updater", "check", False), once[0], *once]
    gone, busy = (caused("HTTPError", http=each) for each in (404, 503))
    ready = [each.replace(b"parado", b"pronta") for each in (gone, busy)]
    assert opened(tmp_path, second, gone, *ready, first) == [20, *[600] * 5]
    faults, failing = recorded[::2], recorded[1::2]
    types = [each["fault"]["type"] for each in faults]
    others = ["KeyError", *["HTTPError"] * 3, "LookupError"]
    assert types == ["URLError", *["LookupError"] * 2, *others]
    told = [(each["process"], each.get("code"), each["opens"]) for each in failing]
    assert told == [("app", "updater.failing", False)] * len(types)
    kept = (tmp_path / "data/logs/aftermath.json").read_text("utf-8")
    assert not [secret for secret in SECRETS if secret in f"{recorded}{kept}"]


def test_a_pc_with_no_network_opens_no_report_and_a_refused_certificate_does(
    tmp_path: Path, recorded: Told
) -> None:
    dropped = "TimeoutError ConnectionResetError ConnectionAbortedError".split()
    refused = ("URLError", "ConnectionRefusedError")
    offline = [("URLError", "gaierror"), refused, ("RemoteDisconnected",)]
    offline += [("OSError", each) for each in (*dropped, "RemoteDisconnected")]
    offline += [(each,) for each in dropped]
    others = [
        ("URLError", "SSLCertVerificationError"),
        ("OSError", "URLError", "SSLCertVerificationError"),
        ("OSError", "HTTPError"),
        ("OSError", "IncompleteRead"),
        ("OSError",),
        ("PermissionError", "OSError", "URLError"),
    ]
    rest = "Refused HTTPError ValueError BadStatusLine SSLError BrokenPipeError".split()
    others += [each for name in rest for each in ((name,), (name, "URLError"))]
    twice = [caused(*types) for types in (*offline, *others) for _ in range(2)]
    opened(tmp_path, *twice)
    told = [(each["process"], each["opens"]) for each in recorded[::2]]
    quiet = [("updater", False)] * len(offline)
    assert told == [*quiet, *[("updater", True)] * len(others)]


def test_an_error_comes_whole_and_is_quiet_only_when_the_network_stopped_the_round(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(Served.files, "/setup.exe")
    denied = [PermissionError(13, "x") for _ in range(run_state.TRIES)]
    states = [
        left(tmp_path / "check", 0),
        left(tmp_path / "signature", 1),
        left(tmp_path / "download", 2),
        left(tmp_path / "denied", 0, *denied),
        *(left(tmp_path / str(each), 0, OSError(each, "x")) for each in (28, 5)),
        left(tmp_path / "served", 7),
    ]
    states.insert(3, b'"line": 1'.join(states[2].rsplit(b'"line": ', 1)))
    opened(tmp_path, *states)
    faults = recorded[::2]
    told = [(each["where"], each["fault"]["type"], each["opens"]) for each in faults]
    quiet = [("check", "URLError", False)] * 2 + [("download", "OSError", False)] * 2
    ours = [("round", "PermissionError", True), *[("round", "OSError", True)] * 2]
    assert told == [*quiet, *ours, ("download", "OSError", True)]
    for each, kept in zip(faults, states, strict=True):
        own = {name: each[name] for name in ("at", "up", "opens")}
        assert each == {**json.loads(kept)["fault"], **own, "process": "updater"}
    served = faults[-1]["fault"]
    assert served["frames"][-1]["function"] == "download"
    assert served["numbers"] == {"http": 404}


def test_a_state_swapped_for_a_bigger_one_as_it_opens_is_held_to_the_limit(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses the swap of an open file, so it closes before the decoding. The
    date is the one of the file that was read, and not of the path right after."""
    bigger, next_ = tmp_path / "bigger", tmp_path / "next"
    current = tmp_path / "atualizacao" / run_state.NAME
    small = state(tmp_path, LookupError(), nova={"versao": "x", "notas": "x"}, log="x")
    app = Opening(tmp_path, mock.Mock())
    opened(tmp_path, None)
    for file in (current, next_):
        file.write_bytes(small)
    os.utime(next_, (0, 5))
    bigger.write_bytes(caused("KeyError") + b" " * (256 << 10))
    swaps, loads, steps = [bigger, next_], json.loads, list[object]()

    class Held(io.FileIO):
        def close(self) -> None:
            if not self.closed:
                steps.append(self.tell())
                super().close()
                os.utime(current, (0, 9))

    def opens(path: Path, mode: str, **_: object) -> Held:
        os.replace(swaps.pop(0), path)
        steps.append(mode)
        return Held(path)

    def decodes(state: bytes) -> object:
        steps.append("decoded")
        return loads(state)

    monkeypatch.setattr(Path, "open", opens)
    monkeypatch.setattr(json, "loads", decodes)
    with pytest.raises(ValueError):
        readers["updater"](app, None)
    seen = hashlib.sha256(small).hexdigest()
    told: dict[str, object] = {"seen": seen, "since": 5, "setups": []}
    assert readers["updater"](app, None) == told
    assert steps == ["rb", (256 << 10) + 1, "rb", len(small), "decoded"]
    assert [each["fault"]["type"] for each in recorded[::2]] == ["LookupError"]


def test_a_damaged_or_huge_state_is_an_error_of_the_read_and_tells_nothing_of_it(
    tmp_path: Path, recorded: Told
) -> None:
    whole = caused("LookupError")
    full = whole + b" " * ((256 << 10) - len(whole))
    torn = whole.replace(b"LookupError", b"Nome Secreto")
    for damaged in (whole[:-9], full + b" ", torn):
        opened(tmp_path, damaged)
    opened(tmp_path, full)
    faults = [each for each in recorded if each["kind"] == "fault"]
    told = [(each["where"], each["fault"]["type"]) for each in faults]
    unread = [("aftermath.updater", each) for each in ("JSONDecodeError", "ValueError")]
    assert told == [*unread, unread[1], ("check", "LookupError")]
    assert "Secreto" not in str(recorded)
    (tmp_path / "unreadable/atualizacao" / run_state.NAME).mkdir(parents=True)
    with pytest.raises(OSError):
        readers["updater"](Opening(tmp_path / "unreadable", mock.Mock()), None)
