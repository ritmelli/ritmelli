import subprocess
import sys
from pathlib import Path

import pytest

from ritmelli.machine import error_dialog

TEST = Path(__file__).with_name("error_dialog_test.py")
STOP = "        if not until.is_alive():\n            user32.KillTimer(None, WPARAM(timer))\n"
KEEP = "_kept_for_windows[user32.SetTimer(None, 0, EVERY_MS, turn)] = turn"
PLANTS = {
    "no plant": ("", ""),
    "never stops": (STOP, ""),
    "stops at the first beat": ("if not until.is_alive():", "if True:"),
    "gives no turn": ("        until.join(TURN_S)\n", ""),
    "is not kept": (KEEP, "user32.SetTimer(None, 0, EVERY_MS, turn)"),
    "no plant again": ("", ""),
}


@pytest.mark.timeout(240)
@pytest.mark.skipif(sys.platform != "win32", reason="the timers of Windows")
def test_the_plants_of_the_message_loop(capfd: pytest.CaptureFixture[str]) -> None:
    file = Path(error_dialog.__file__)
    source = file.read_bytes()
    codes = dict[str, int]()
    for name, (old, new) in PLANTS.items():
        text = source.decode("utf-8").replace("\r\n", "\n")
        assert old in text
        file.write_bytes(text.replace(old, new, 1).encode() if old else source)
        try:
            done = subprocess.run(
                [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", "message_loop", str(TEST)],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
        finally:
            file.write_bytes(source)
        codes[name] = done.returncode
        told = [each for each in done.stdout.splitlines() if each.startswith(("E  ", ">", "Windows fatal")) or " in " in each]
        fatal = [each for each in done.stderr.splitlines() if "fatal" in each]
        with capfd.disabled():
            print(f"\nPLANT {name} | exit {done.returncode} | {told[:3]} {told[-1:]} {fatal}", flush=True)
    assert [name for name, code in codes.items() if not code] == ["no plant", "no plant again"]
