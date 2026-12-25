"""Item 3: run_to_end over a task that is on this Windows, with the tasks.py in the tree.

    run_task.py <label> <folder of the clock files> <case>

case 70 and case 0: a task that runs as SYSTEM and exits with that code.
case running: a task with IgnoreNew that runs for 60 s already runs when run_to_end is called.
"""

import hashlib
import json
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from ritmelli.diagnostics import calls
from ritmelli.machine import tasks
from ritmelli.machine.installed import system32

LABEL, FOLDER, CASE = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
NAME = "\\Ritmelli proof\\Nome Secreto"
PLANTED = (
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    "C:\\Users\\fulano\\Music\\Nome Secreto.m4a",
    "tok_segredo",
)
SECONDS = 60
POWERSHELL = system32("WindowsPowerShell\\v1.0\\powershell.exe")
LOOK = (
    "$t = Get-ScheduledTask -TaskPath '\\Ritmelli proof\\' -TaskName 'Nome Secreto';"
    " $i = $t | Get-ScheduledTaskInfo;"
    " \"$($t.State)|$($i.LastRunTime.ToString('HH:mm:ss'))|$($i.LastRunTime.Ticks)|$($i.LastTaskResult)\""
)


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]


def xml(command, arguments):
    text = tasks.MIC_XML
    start, end = text.index("<Description>") + len("<Description>"), text.index("</Description>")
    text = text[:start] + " | ".join(PLANTED) + text[end:]
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in text
    assert "<UserId>S-1-5-18</UserId>" in text
    return text.replace("--microfone instala-todos", arguments)


def look():
    return tasks.run([POWERSHELL, "-NoProfile", "-Command", LOOK], 30.0)[1].strip()


told = []
calls.record_with(told.append)
source = Path(tasks.__file__).read_bytes()
print(f"== {LABEL}, case {CASE}: tasks.py sha256 {hashlib.sha256(source).hexdigest()[:12]},"
      f" records the result: {b'mic_setup.task_failed' in source}")
FOLDER.mkdir(parents=True, exist_ok=True)
clock = FOLDER / f"clock-{LABEL}-{CASE}.txt"
clock.unlink(missing_ok=True)
stamp = f"[DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ss.fff') | Out-File -Append -Encoding ascii '{clock}'"
if CASE == "running":
    body = (f"[Security.Principal.WindowsIdentity]::GetCurrent().User.Value | Out-File -Append -Encoding ascii '{clock}';"
            f" {stamp}; Start-Sleep {SECONDS}; {stamp}; exit 0")
else:
    body = (f"[Security.Principal.WindowsIdentity]::GetCurrent().User.Value | Out-File -Append -Encoding ascii '{clock}';"
            f" {stamp}; exit {CASE}")
bad = []
samples = []
try:
    code, out = tasks.create(NAME, xml(POWERSHELL, f'-NoProfile -Command "{body}"'), POWERSHELL)
    print("create", code, out.strip())
    assert code == 0
    query = tasks.run([system32("schtasks.exe"), "/query", "/tn", NAME, "/xml"], 30.0)[1]
    missing = [text for text in PLANTED if text not in query]
    print("the planted texts in the task on Windows:", "all 8" if not missing else f"MISSING {missing}")
    bad += missing
    print("before:", look())
    if CASE == "running":
        code, out = tasks.run([system32("schtasks.exe"), "/run", "/tn", NAME], 30.0)
        print(now(), "first start:", code, out.strip())
        for _ in range(60):
            if clock.exists() and len(clock.read_text().split()) >= 2:
                break
            time.sleep(0.5)
        print(now(), "it runs, before run_to_end:", look())
        stop = threading.Event()

        def sample():
            while not stop.is_set():
                samples.append((now(), look()))
                stop.wait(3.0)

        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
    began, at = time.monotonic(), now()
    answer = tasks.run_to_end(NAME)
    took, ended = time.monotonic() - began, now()
    if CASE == "running":
        stop.set()
        sampler.join(30)
        shown = None
        for when, seen in samples:
            if seen != shown:
                print(f"   {when} state|last run|ticks|last result: {seen}")
                shown = seen
        print(f"   {len(samples)} looks, the last at {samples[-1][0]}: {samples[-1][1]}")
    print(f"run_to_end: called {at}, came back {ended}, after {took:.1f} s: {answer!r}")
    lines = clock.read_text().split()
    print("the task wrote: account", lines[0], "start and end", lines[1:])
    print("after:", look())
    print("records:", json.dumps(told, default=float))
    if lines[0] != "S-1-5-18":
        bad.append("not SYSTEM")
    if CASE == "running":
        if len(lines) != 3:
            bad.append(f"the first run did not end once: {lines}")
        elif ended < lines[2]:
            bad.append(f"came back at {ended}, before the end of the run at {lines[2]}")
        if told:
            bad.append("a record of a run that ended with 0")
    else:
        if answer is not None:
            bad.append(f"run_to_end gave {answer!r}")
        want = [("reason", "mic_setup.task_failed", {"exit": 70})] if (CASE, LABEL) == ("70", "head") else []
        if [(one["kind"], one.get("code"), one.get("numbers")) for one in told] != want:
            bad.append(f"the records are not {want}")
    text = json.dumps(told, default=float, ensure_ascii=False)
    held = [one for one in PLANTED if one in text or json.dumps(one)[1:-1] in text]
    print("planted texts in the records:", held or "none")
    bad += held
finally:
    tasks.delete(NAME, end=True)
    print("deleted:", not tasks.exists(NAME))
(FOLDER / f"answer-{LABEL}-{CASE}.txt").write_text(repr(answer))
print("CASE", CASE, LABEL, "WRONG " + "; ".join(bad) if bad else "OK")
sys.exit(1 if bad else 0)
