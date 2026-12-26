"""Item 7: the refusal of text 3 with a time at each end of the calendar, in a key of its own."""

import os
import sys
import winreg
from datetime import datetime

from ritmelli.machine.setup_choice import refusal

ENDS = ("0001-01-01 00:00:00", "9999-12-31 23:59:59")
USUAL = "2026-04-03 10:20:30"
PATH = rf"Software\ritmelli-setup-test-{os.getpid()}"
wrong = 0


def alone(at: str) -> str:
    try:
        return str(datetime.strptime(at, "%Y-%m-%d %H:%M:%S").astimezone())
    except Exception as error:
        return f"raises {type(error).__name__}"


with winreg.CreateKey(winreg.HKEY_CURRENT_USER, PATH) as root:
    winreg.HKEY_LOCAL_MACHINE = root
    try:
        with winreg.CreateKey(root, r"SOFTWARE\Ritmelli") as key:
            winreg.SetValueEx(key, "Metricas", 0, winreg.REG_DWORD, 0)
            winreg.SetValueEx(key, "MetricasVersao", 0, winreg.REG_DWORD, 3)
            for at in (*ENDS, USUAL):
                winreg.SetValueEx(key, "MetricasQuando", 0, winreg.REG_SZ, at)
                try:
                    found = refusal()
                    good = found is not None and found.text == "3"
                    if at == USUAL:
                        good = good and str(found.at) == alone(at)
                except Exception as error:
                    found, good = f"RAISES {type(error).__name__}", False
                wrong += not good
                print(at, "| the conversion alone:", alone(at), "|", found, "|", "OK" if good else "WRONG")
    finally:
        for each in (rf"{PATH}\SOFTWARE\Ritmelli", rf"{PATH}\SOFTWARE", PATH):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, each)
sys.exit(1 if wrong else 0)
