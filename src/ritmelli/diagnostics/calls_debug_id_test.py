from ritmelli import diagnostics
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.crash_test import CODEC
from ritmelli.diagnostics.trace_test import SECRETS


def test_a_reason_names_a_dll_only_by_a_debug_id_in_its_form(recorded: Told) -> None:
    good = CODEC.debug_id
    given = (good, *SECRETS, f"{good} {SECRETS[0]}")
    for each in given:
        diagnostics.reason("filter.installed", each, hosts=1)
    whole = [("filter.installed", {"hosts": 1})] * len(given)
    assert [(told["code"], told["numbers"]) for told in recorded] == whole
    [named, *others] = recorded
    assert named["debug_id"] == good
    assert not any("debug_id" in told for told in others)
