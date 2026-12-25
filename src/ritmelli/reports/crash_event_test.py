from typing import Any

import pytest

from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT, lines

DEBUG_ID = "812bb686-c3d7-498e-930a-3ad751eae3e9-1"
UNNAMED = {"name": "micfx.dll", "version": "1.2.0.0"}
CODE = {"exception": 3221225477}
CRASH: dict[str, Any] = {
    "kind": "crash",
    "process": "filter",
    "module": {**UNNAMED, "debug_id": DEBUG_ID},
    "numbers": {**CODE, "offset": 6699, "size": 151552},
}
PLACE = ["micfx.dll", "1.2.0.0", "0x1a2b"]


def test_a_crash_with_a_debug_id_gives_sentry_the_address_and_the_module() -> None:
    _, event = lines(opened=CRASH)
    assert (event["platform"], event["level"]) == ("native", "fatal")
    at = {"instruction_addr": "0x1a2b", "addr_mode": "rel:0", "package": "micfx.dll"}
    trace = {"instruction_addr_adjustment": "none", "frames": [at]}
    raised = {"type": "0xC0000005", "stacktrace": trace}
    assert event["exception"] == {"values": [raised]}
    image = {"type": "pe", "image_addr": "0x0", "image_size": 151552}
    files = {"code_file": "micfx.dll", "debug_file": "micfx.pdb", "debug_id": DEBUG_ID}
    assert event["debug_meta"] == {"images": [image | files]}
    assert event["contexts"]["opened"] == CRASH
    assert not {"fingerprint", "logentry", "threads"} & event.keys()
    report = Report.read(REPORT | {"opened": CRASH})
    assert report and report.opened and report.opened.grouping() == PLACE


@pytest.mark.parametrize(
    ("changes", "place"),
    [
        ({"module": UNNAMED}, PLACE),
        ({"module": {"name": "other"}, "numbers": CODE}, ["other"]),
        ({"numbers": CODE}, PLACE[:2]),
    ],
)
def test_a_crash_that_sentry_cannot_look_up_is_a_line_of_text(
    changes: dict[str, Any], place: list[str]
) -> None:
    _, event = lines(opened=CRASH | changes)
    assert (event["platform"], event["level"]) == ("python", "error")
    assert event["logentry"] == {"formatted": " ".join(("crash", *place))}
    assert event["fingerprint"] == place
    assert event["contexts"]["opened"] == CRASH | changes
    assert not {"exception", "debug_meta"} & event.keys()


def test_a_noted_crash_tells_its_module_apart_from_the_app_that_wrote_it() -> None:
    build = {"at": "2025-06-15T13:00Z", "version": "1.1.9", "commit": "d1"}
    _, event = lines(noted=[CRASH | build])
    assert event["contexts"]["noted_1"] == CRASH | build | {"traces": []}
