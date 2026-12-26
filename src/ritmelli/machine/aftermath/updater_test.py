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


def test_each_error_of_the_update_task_is_told_once_each_time_the_app_opens(
    tmp_path: Path, recorded: Told
) -> None:
    text = " ".join(SECRETS)
    first = state(tmp_path, LookupError(text), nova={"notas": SECRETS}, log=text)
    second, well = caused("KeyError"), b'{"estado": "pronta"}'
    opened(tmp_path, None, first, first, second, well, first, second)
    told = [(each["process"], each["where"], each["opens"]) for each in recorded]
    assert told == [("updater", "round", True), ("updater", "check", True)]
    opened(tmp_path, second)
    types = [each["fault"]["type"] for each in recorded]
    assert types == ["LookupError", "KeyError", "KeyError"]
    assert not [secret for secret in SECRETS if secret in str(recorded)]


def test_a_pc_with_no_network_opens_no_report_and_a_refused_certificate_does(
    tmp_path: Path, recorded: Told
) -> None:
    dropped = "TimeoutError ConnectionResetError ConnectionAbortedError".split()
    offline = [("URLError", "gaierror"), ("RemoteDisconnected",), ("IncompleteRead",)]
    offline += [("OSError", each) for each in dropped]
    others = [("URLError", "SSLCertVerificationError"), ("OSError", "HTTPError")]
    opened(tmp_path, *(caused(*types) for types in (*offline, *others)))
    opens = [each["opens"] for each in recorded]
    assert opens == [False] * len(offline) + [True] * len(others)


def test_a_damaged_or_huge_state_is_an_error_of_the_read_and_tells_nothing_of_it(
    tmp_path: Path, recorded: Told
) -> None:
    whole = caused("LookupError")
    full = whole + b" " * ((256 << 10) - len(whole))
    torn = whole.replace(b"LookupError", b"Nome Secreto")
    cut, nested = whole[:-9], b"[" * 20_000
    for damaged in (b"", b"[]", cut, full + b" ", torn, nested, b'{"fault": 5}'):
        opened(tmp_path, damaged)
    opened(tmp_path, full)
    told = [(each["where"], each["fault"]["type"]) for each in recorded]
    unread = [("aftermath.updater", "ValueError")] * 5
    unread += [("aftermath.updater", each) for each in ("RecursionError", "TypeError")]
    assert told == [*unread, ("check", "LookupError")]
    assert "Secreto" not in str(recorded)
