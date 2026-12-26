"""Puts one plant in the tree. It stops when the text to change is not there exactly once."""

import sys
from pathlib import Path

INSTALLATION = "src/ritmelli/reports/installation.py"
CONSENT = "src/ritmelli/reports/consent.py"
LOST = """    if since is None and agreed(telemetry, shown):
        return replace(telemetry, choice=None, text_version=None)
"""
REFUSED = "    if refused is not None:\n"
PLANTS = {
    "no-code": (
        INSTALLATION,
        "return self._code is not None and agreed(telemetry, shown)",
        "return agreed(telemetry, shown)",
    ),
    "time-ignored": (CONSENT, "(refused.at is not None and refused.at > since)", "True"),
    "sending-2": (CONSENT, "SENDING = 3", "SENDING = 2"),
    "text-2-needs-code": (
        CONSENT,
        "if since is None and agreed(telemetry, shown):",
        'if since is None and telemetry.choice == "on" and telemetry.text_version == shown:',
    ),
    "conversion": (
        INSTALLATION,
        "with suppress(OverflowError, OSError, ValueError):",
        "with suppress():",
    ),
    "english-only": (
        CONSENT,
        'case {"usage.version": {"en": str(en), "pt": str(pt)}} if en == pt:',
        'case {"usage.version": {"en": str(en)}}:',
    ),
}

name = sys.argv[1]
if name == "order":
    path = Path(CONSENT)
    source = path.read_text("utf-8")
    assert source.count(LOST) == source.count(REFUSED) == 1
    planted = source.replace(LOST, "").replace(REFUSED, LOST + REFUSED)
else:
    file, before, after = PLANTS[name]
    path = Path(file)
    source = path.read_text("utf-8")
    assert source.count(before) == 1
    planted = source.replace(before, after)
assert planted != source
path.write_text(planted, "utf-8", newline="\n")
