from ritmelli.diagnostics import crash
from ritmelli.diagnostics.calls_test import Told

FOUND = {"exception": 0xC0000005, "pid": 4012}


def test_a_crash_says_its_process_and_numbers_and_never_the_module(
    recorded: Told,
) -> None:
    crash("filter", opens=False, **FOUND)
    [told] = recorded
    del told["at"], told["up"]
    assert told == {
        "kind": "crash",
        "opens": False,
        "process": "filter",
        "module": "other",
        "numbers": FOUND,
    }
