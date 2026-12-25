import pytest

from ritmelli.diagnostics import Module, crash
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.trace_test import SECRETS

RUNTIME = Module("VCRUNTIME140.DLL", "14.38.33130.0", None)
CODEC = Module(
    "_codec.cp312-win_amd64.pyd", "1.2.0.0", "7c395b1e-b5ba-4dbf-b434-a693d0b1ae7e-1c"
)
FOUND = {"exception": 0xC0000005, "pid": 4012}
PLACE = {"offset": 6699, "size": 151552, "stamp": 1798232825}


@pytest.mark.parametrize(
    ("module", "debug_id"), [(RUNTIME, {}), (CODEC, {"debug_id": CODEC.debug_id})]
)
def test_a_crash_names_its_module_and_the_place_in_it(
    recorded: Told, module: Module, debug_id: dict[str, str]
) -> None:
    crash("filter", module, opens=True, **FOUND, **PLACE)
    [told] = recorded
    del told["at"], told["up"]
    assert told == {
        "kind": "crash",
        "opens": True,
        "process": "filter",
        "module": module.name,
        "version": module.version,
        **debug_id,
        "numbers": FOUND | PLACE,
    }


def test_a_module_out_of_form_is_other_with_no_number_that_tells_which(
    recorded: Told,
) -> None:
    strange = [
        CODEC._replace(**{field: text})
        for field, good in CODEC._asdict().items()
        for secret in SECRETS
        for text in (
            secret,
            f"{good} {secret} {good}",
            f"{secret}/{good}",
            rf"{secret}\{good}",
        )
    ]
    for module in (None, *strange):
        crash("filter", module, opens=False, **FOUND, **PLACE)
        told = recorded.pop()
        del told["at"], told["up"]
        assert told == {
            "kind": "crash",
            "opens": False,
            "process": "filter",
            "module": "other",
            "numbers": FOUND,
        }, module
