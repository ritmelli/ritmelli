"""Item 8: the usage text with 3 in both languages, one byte of its two version lines changed at a
time. What the page serves in each language against what consent.text and may answer."""

import shutil
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.reports.consent import TEXTS, text
from ritmelli.reports.installation import Installation
from ritmelli.transports.screen import texts, ui_folder

YES = TelemetryState("on", "3")
LISTED = b'27" x'
LINES = b'en = "3"\npt = "3"\n'
wrong = 0


def served(ui: Path, lang: str) -> str:
    try:
        return str(texts({"messages": {}}, ui, lang)["usage.version"])
    except Exception as error:
        return f"no text ({type(error).__name__})"


def tried(ui: Path, installation: Installation, files: list[bytes]) -> Counter[str]:
    global wrong
    seen: Counter[str] = Counter()
    for raw in files:
        (ui / TEXTS).write_bytes(raw)
        en, pt = served(ui, "en"), served(ui, "pt")
        both = en == pt == "3"
        try:
            version = text(ui)
            may = installation.may(YES, version)
        except Exception as error:
            seen[f"RAISED {type(error).__name__}"] += 1
            wrong += 1
            continue
        page = "both 3" if both else "no text" if "no text" in en + pt else "not both 3"
        seen[f"page: {page}, may {may}"] += 1
        if may and not both:
            if seen["WRONG"] < 3:
                print("   WRONG: en", en, "| pt", pt, "| consent.text", version, "| may", may)
            seen["WRONG"] += 1
            wrong += 1
    return seen


with TemporaryDirectory() as top:
    whole, alone = Path(top, "whole"), Path(top, "alone")
    for file in (ui_folder() / "src").glob("**/texts.toml"):
        copy = whole / file.relative_to(ui_folder())
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, copy)
    (alone / TEXTS).parent.mkdir(parents=True)
    real = (ui_folder() / TEXTS).read_bytes()
    now = LINES.replace(b"3", b"2")
    assert real.count(now) == 1
    valid = real.replace(now, LINES)
    start = valid.index(LINES)
    installation = Installation(Path(top, "reports"))
    installation.draw()

    def changed(values: bytes) -> list[bytes]:
        return [
            valid[:at] + bytes([value]) + valid[at + 1 :]
            for at in range(start, start + len(LINES))
            for value in values
        ]

    control = tried(whole, installation, [valid])
    print("control, no byte changed:", dict(control))
    wrong += control != {"page: both 3, may True": 1}
    print(len(LINES), "positions, each with every texts.toml of the page")
    for value in LISTED:
        print("  byte", repr(chr(value)), dict(tried(whole, installation, changed(bytes([value])))))
    print("  all 256 bytes, the usage text alone", dict(tried(alone, installation, changed(bytes(range(256))))))
print("ITEM 8 SWEEP", f"WRONG {wrong}" if wrong else "OK")
sys.exit(1 if wrong else 0)
