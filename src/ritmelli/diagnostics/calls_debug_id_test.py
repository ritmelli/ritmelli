from ritmelli import diagnostics
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.trace_test import SECRETS

DEBUG_ID = "7c395b1e-b5ba-4dbf-b434-a693d0b1ae7e-1c"


def test_a_reason_names_a_dll_only_by_a_debug_id_in_its_form(recorded: Told) -> None:
    given = (DEBUG_ID, *SECRETS, f"{DEBUG_ID} {SECRETS[0]}")
    for each in given:
        diagnostics.reason("filter.installed", each, hosts=1)
    whole = [("filter.installed", {"hosts": 1})] * len(given)
    assert [(told["code"], told["numbers"]) for told in recorded] == whole
    [named, *others] = recorded
    assert named["debug_id"] == DEBUG_ID
    assert not any("debug_id" in told for told in others)
