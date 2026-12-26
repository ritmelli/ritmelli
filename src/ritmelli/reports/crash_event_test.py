from typing import Any

import pytest

from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT, lines

DEBUG_ID = "812bb686-c3d7-498e-930a-3ad751eae3e9-1b"
NO_DEBUG_ID = {"name": "micfx.dll", "version": "1.2.0.0"}
CODE = {"exception": 3221225477}
CRASH: dict[str, Any] = {
    "kind": "crash",
    "process": "filter",
    "module": {**NO_DEBUG_ID, "debug_id": DEBUG_ID},
    "numbers": {**CODE, "offset": 6699, "size": 151552},
}
PLACE = ["micfx.dll", "1.2.0.0", "0x1a2b"]
NOT_AN_IP = {"version": "v1.2.0.0"}


def test_a_crash_with_a_debug_id_gives_sentry_the_address_and_the_module() -> None:
    _, event = lines(opened=CRASH, noted=[CRASH])
    assert (event["platform"], event["level"]) == ("native", "fatal")
    at = {"instruction_addr": "0x1a2b", "addr_mode": "rel:0", "package": "micfx.dll"}
    trace = {"instruction_addr_adjustment": "none", "frames": [at]}
    raised = {"type": "0xC0000005", "stacktrace": trace}
    assert event["exception"] == {"values": [raised]}
    image = {"type": "pe", "image_addr": "0x0", "image_size": 151552}
    files = {"code_file": "micfx.dll", "debug_file": "micfx.pdb", "debug_id": DEBUG_ID}
    assert event["debug_meta"] == {"images": [image | files]}
    told = CRASH | {"module": CRASH["module"] | NOT_AN_IP}
    assert event["contexts"]["opened"] == told
    assert event["contexts"]["noted_1"] == told | {"traces": []}
    assert not {"fingerprint", "logentry", "threads"} & event.keys()
    report = Report.read(REPORT | {"opened": CRASH})
    assert report and report.opened and report.opened.grouping() == PLACE


@pytest.mark.parametrize(
    ("changes", "place", "module"),
    [
        ({"module": NO_DEBUG_ID}, PLACE, NO_DEBUG_ID | NOT_AN_IP),
        ({"module": {"name": "other"}, "numbers": CODE}, ["other"], {"name": "other"}),
    ],
)
def test_a_crash_that_sentry_cannot_look_up_is_a_line_of_text(
    changes: dict[str, Any], place: list[str], module: dict[str, str]
) -> None:
    _, event = lines(opened=CRASH | changes)
    assert (event["platform"], event["level"]) == ("python", "error")
    assert event["logentry"] == {"formatted": " ".join(("crash", *place))}
    assert event["fingerprint"] == place
    assert event["contexts"]["opened"] == CRASH | changes | {"module": module}
    assert not {"exception", "debug_meta"} & event.keys()
