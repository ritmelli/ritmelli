import json
from pathlib import Path

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath.start_test import opened, state
from ritmelli.reports.allowlist_test import SECRETS


def caused(*types: str) -> bytes:
    """The state after a round that failed with the first type, caused by the others."""
    first, *causes = [{"type": each, "frames": list[object]()} for each in types]
    fault: dict[str, object] = {**first, "causes": causes, "numbers": {}}
    told = {"kind": "fault", "opens": True, "where": "check", "fault": fault}
    return json.dumps({"estado": "parado", "erro": "x", "fault": told}).encode()


def test_each_round_that_failed_is_told_once_also_when_the_app_opens_again(
    tmp_path: Path, recorded: Told
) -> None:
    text = " ".join(SECRETS)
    first = state(tmp_path, LookupError(text), nova={"notas": SECRETS}, log=text)
    later = first.replace(json.loads(first)["quando"].encode(), b"later")
    well = b'{"estado": "pronta"}'
    opened(tmp_path, well, first, None, first, later)
    opened(tmp_path, later)
    faults, failing = recorded[::2], recorded[1::2]
    told = [(each["process"], each["where"], each["opens"]) for each in faults]
    assert told == [("updater", "round", True)] * 2
    told = [(each["process"], each.get("code"), each["opens"]) for each in failing]
    assert told == [("app", "updater.failing", False)] * 2
    kept = (tmp_path / "data/logs/aftermath.json").read_text("utf-8")
    assert not [secret for secret in SECRETS if secret in f"{recorded}{kept}"]


def test_a_pc_with_no_network_opens_no_report_and_a_refused_certificate_does(
    tmp_path: Path, recorded: Told
) -> None:
    dropped = "TimeoutError ConnectionResetError ConnectionAbortedError".split()
    offline = [("URLError", "gaierror"), ("RemoteDisconnected",)]
    offline += [("OSError", each) for each in dropped]
    others = [("URLError", "SSLCertVerificationError"), ("OSError", "HTTPError")]
    opened(tmp_path, *(caused(*types) for types in (*offline, *others)))
    faults, failing = recorded[::2], recorded[1::2]
    opens = [False] * len(offline) + [True] * len(others)
    assert [(each["kind"], each["opens"]) for each in faults] == [
        ("fault", each) for each in opens
    ]
    assert [each.get("code") for each in failing] == ["updater.failing"] * len(opens)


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
    errors = ("JSONDecodeError", "ValueError", "ValueError")
    unread = [("aftermath.updater", each) for each in errors]
    assert told == [*unread, ("check", "LookupError")]
    assert "Secreto" not in str(recorded)
