"""What the setup and the task get when the registry refuses the silent devices: the same on each tree."""

import json
import sys
import tempfile
from pathlib import Path

from ritmelli.machine import filter_dll, mic_check, mic_setup, mic_slots, protected_folder, tasks
from ritmelli.machine.installed import SAVED_KEY
from ritmelli.machine.mic_check_test import IN_USE, UMC_IN, UMC_OUT, Sd
from ritmelli.machine.mic_setup_test import PC
from ritmelli.machine.mic_slots_test import EP

mic_check.WAIT_S, mic_check.AGAIN_S, mic_check.SETTLE_S = 0.05, 0, 0
OURS = rf"hklm\{SAVED_KEY}".lower()
CASES = {
    "the registry refuses": ({OURS}, False),
    "a microphone and the registry refuse": ({OURS, rf"{OURS}\{EP}".lower()}, True),
    "nothing refuses": (set(), False),
}
protected_folder.unprotected_reason = lambda: None
for case, (locked, microphone) in CASES.items():
    for way in ("setup", "task"):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            (app / "_internal").mkdir()
            (app / "_internal" / "version.txt").write_text("1.2.0", "ascii")
            (app / "_internal" / "commit.txt").write_text("0" * 40, "ascii")
            pc = PC()
            pc.locked = locked
            if microphone:
                pc.mic({})
            for module in (mic_slots, mic_check, filter_dll):
                module.winreg = pc
            tasks.create = pc.record("create", (0, ""))
            filter_dll.place = pc.record("place", True)
            filter_dll.restart = pc.record("restart")
            sys.frozen, sys.executable = True, str(app / "ritmelli.exe")
            sys.modules["sounddevice"] = Sd((IN_USE, 1, 0, "refuses"), (UMC_IN, 1, 0, "silent"), (UMC_OUT, 0, 1, "silent"))
            saved = app / "for_the_setup.json"
            code = mic_setup.main(["instala-todos", "--tarefa", "--saida", str(saved)] if way == "setup" else ["instala-todos"])
            told = saved.read_text("ascii") if way == "setup" else "no --saida"
            print(f"{case}, {way}: exit {code}, {told}, restarts {sum(call[0] == 'restart' for call in pc.calls)}")
            result = app / "microfone" / "result.json"
            kept = json.loads(result.read_text("ascii")) if result.exists() else None
            print(f"{case}, {way}: {json.dumps(kept)}", file=sys.stderr)
