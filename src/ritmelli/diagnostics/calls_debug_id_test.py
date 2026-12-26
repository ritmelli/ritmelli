from ritmelli import diagnostics
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.crash_test import CODEC
from ritmelli.diagnostics.trace_test import SECRETS


def test_a_reason_names_a_dll_only_by_a_debug_id_in_its_form(recorded: Told) -> None:
    good = CODEC.debug_id
    for given in (good, *SECRETS, f"{good} {SECRETS[0]}"):
        diagnostics.reason("filter.installed", given, hosts=1)
    [named, *others] = recorded
    assert (named["debug_id"], named["numbers"]) == (good, {"hosts": 1})
    assert [told["numbers"] for told in others] == [{"hosts": 1}] * len(others)
    assert not any("debug_id" in told for told in others)
