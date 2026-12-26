"""Item 6: a valid installation.json with one byte changed at a time, then times no date holds."""

import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.reports.installation import Installation

YES = TelemetryState("on", "3")
LISTED = b"E-9N "
TIMES = "1798236369E845092 1e300 -1e300 -1.5 1e17 NaN Infinity -Infinity -1798236369.845092"
GOOD = b"1798236369.845092"
wrong = 0


def tried(folder: Path, files: list[bytes]) -> dict[str, int]:
    global wrong
    seen: Counter[str] = Counter()
    for raw in files:
        (folder / "installation.json").write_bytes(raw)
        try:
            found = Installation(folder)
            code, since, may = found.id, found.since, found.may(YES, "3")
        except Exception as error:
            if not seen[f"RAISED {type(error).__name__}"]:
                print("   first", type(error).__name__, "at", raw)
            seen[f"RAISED {type(error).__name__}"] += 1
            wrong += 1
            continue
        seen["a code, may True" if code and may else "no code, may False"] += 1
        if (code is None) != (since is None) or may != (code is not None):
            seen["WRONG: code, time and may disagree"] += 1
            wrong += 1
    return dict(seen)


def changed(valid: bytes, values: bytes) -> list[bytes]:
    places = range(len(valid))
    return [valid[:at] + bytes([v]) + valid[at + 1 :] for at in places for v in values]


print(sys.platform, sys.version.split()[0])
with TemporaryDirectory() as top:
    folder = Path(top)
    drawer = Installation(folder)
    drawer.draw()
    drawn = (folder / "installation.json").read_bytes()
    again = Installation(folder)
    control = again.id == drawer.id and again.since == drawer.since and again.may(YES, "3")
    print("control, the file of draw() as it is reads as its code and may is", control)
    wrong += not control
    fixed = drawn.replace(json.dumps(json.loads(drawn)["since"]).encode(), GOOD)
    assert fixed.count(GOOD) == 1
    for name, valid in (("time of now", drawn), (GOOD.decode(), fixed)):
        print(name, "|", len(valid), "positions")
        for value in LISTED:
            print("  byte", repr(chr(value)), tried(folder, changed(valid, bytes([value]))))
        print("  all 256 bytes", tried(folder, changed(valid, bytes(range(256)))))
    for time in TIMES.split():
        print("since", time, tried(folder, [fixed.replace(GOOD, time.encode())]))
print("ITEM 6 SWEEP", f"WRONG {wrong}" if wrong else "OK")
sys.exit(1 if wrong else 0)
