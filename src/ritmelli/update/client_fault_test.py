import json
import ssl
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from ritmelli import diagnostics
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.update import client, client_test
from ritmelli.update.client_test import BASE, NEW, VERSION, Fake, Served, publish, run

type State = dict[str, Any]


class Broken(Fake):
    def app_open(self) -> bool:
        raise RuntimeError(" ".join(SECRETS))


def failed(folder: Path) -> dict[str, State]:
    """The state after a round that fails in each place: at a manifest whose error names
    its address, at a download whose error names the folder, and past both."""
    publish()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(client, "MANIFEST_MAX", 1)
        check, _ = run(folder)
    in_the_way = folder / f"Ritmelli-{NEW}-setup.exe{client.DOWNLOADING}"
    in_the_way.mkdir()
    download, _ = run(folder)
    in_the_way.rmdir()
    past_both, _ = run(folder, Broken())
    return {"check": check, "download": download, "round": past_both}


def test_a_failed_round_keeps_where_it_broke_and_no_text_of_the_error(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "fulano"
    states = failed(folder)
    texts = {"check": BASE, "download": folder.name, "round": SECRETS[0]}
    broke = {"check": "fetch", "download": "_download", "round": "app_open"}
    for where, state in states.items():
        fault = state["fault"]
        ours = [each["function"] for each in fault["fault"]["frames"] if each["ours"]]
        told = (state["estado"], fault["kind"], fault["where"], ours[-1])
        assert told == ("parado", "fault", where, broke[where])
        assert texts[where] in state["erro"]
        kept = json.dumps(fault, ensure_ascii=False)
        assert not [text for text in (*SECRETS, "127.0.0.1") if text in kept]


def test_a_refused_certificate_says_its_code_until_a_round_goes_well(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = ssl.SSLCertVerificationError(1, "self-signed certificate")
    refused.verify_code = 18
    publish(VERSION)
    with monkeypatch.context() as patch:
        patch.setattr(client_test, "BASE", BASE.replace("http:", "https:"))
        patch.setattr(ssl.SSLContext, "wrap_socket", mock.Mock(side_effect=refused))
        state: State = run(tmp_path)[0]
    fault = state["fault"]["fault"]
    causes = [each["type"] for each in fault["causes"]]
    assert (fault["type"], causes) == ("URLError", ["SSLCertVerificationError"])
    assert fault["numbers"]["verify_code"] == 18
    after, _ = run(tmp_path)
    assert after["nova"] is None and not {"erro", "fault"} & after.keys()


def test_a_download_that_gave_up_says_what_the_server_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(client.time, "sleep", mock.Mock())
    monkeypatch.delitem(Served.files, "/setup.exe")
    publish()
    state: State = run(tmp_path)[0]
    fault = state["fault"]["fault"]
    causes = [each["type"] for each in fault["causes"]]
    assert (state["fault"]["where"], fault["type"]) == ("download", "OSError")
    assert (causes, fault["numbers"]) == (["HTTPError"], {"http": 404})


def test_an_error_that_cannot_be_described_still_ends_the_round_with_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = mock.Mock(side_effect=RuntimeError)
    monkeypatch.setattr(diagnostics, "described", broken)
    for state in failed(tmp_path).values():
        assert state["estado"] == "parado"
        assert state["erro"] and "fault" not in state
