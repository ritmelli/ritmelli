"""Item 3: the command of STATUS over the object of a task already deleted, in Windows PowerShell 5.1."""

import sys

from ritmelli.machine import tasks
from ritmelli.machine.filter_dll import POWERSHELL
from ritmelli.machine.installed import system32

FOLDER, LEAF = "\\Ritmelli proof", "Nome Secreto"
NAME = f"{FOLDER}\\{LEAF}"
SHELL = [system32(POWERSHELL), "-NoProfile", "-Command"]
STATUS = tasks.STATUS.format(folder=FOLDER, leaf=LEAF)
FIRST, REST = STATUS.split(";", 1)
assert FIRST.startswith("$task = Get-ScheduledTask ") and REST.startswith(" $info = $task | Get-ScheduledTaskInfo")
GONE = f"{FIRST}; $task | Unregister-ScheduledTask -Confirm:$false;{REST}"
WITHOUT = GONE.replace("Get-ScheduledTaskInfo -ErrorAction Stop", "Get-ScheduledTaskInfo")
assert WITHOUT != GONE


def made():
    xml = tasks.MIC_XML.replace("--microfone instala-todos", "/c exit 0")
    code, out = tasks.create(NAME, xml, system32("cmd.exe"))
    assert code == 0, out


bad = 0
print("PowerShell", tasks.run([*SHELL, "$PSVersionTable.PSVersion.ToString()"], 30.0)[1].strip())
try:
    for label, command, want, stays in (
        ("STATUS as it is, over a task that is there", STATUS, 0, True),
        ("STATUS over the object of a deleted task", GONE, 1, False),
        ("control: the same, without the -ErrorAction Stop of the second cmdlet", WITHOUT, 0, False),
    ):
        made()
        code, out = tasks.run([*SHELL, command], 60.0)
        there = tasks.exists(NAME)
        good = code == want and there == stays
        bad += not good
        print(f"== {label}: exit {code}, the task is there after: {there} | {'OK' if good else 'WRONG'}")
        print("   " + " ".join(command.split()))
        print("   " + " ".join(out.split())[:300])
    if tasks.exists(NAME):
        tasks.delete(NAME)
    answer = tasks.run_to_end(NAME)
    print("run_to_end over a task that is gone:", " ".join(str(answer).split())[:200])
finally:
    tasks.delete(NAME, end=True)
print("DELETED", "WRONG" if bad else "OK")
sys.exit(1 if bad else 0)
