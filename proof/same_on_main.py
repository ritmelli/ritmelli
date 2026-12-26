import sys

from ritmelli.machine import mic_check, mic_setup
from ritmelli.machine.mic_check_test import HEADSET, IN_USE, MIC, UMC_IN, UMC_OUT, Sd

mic_check.WAIT_S, mic_check.AGAIN_S, mic_check.SETTLE_S = 0.05, 0, 0
mic_check.record = lambda silent: print("recorded", silent)
OTHERS = (UMC_IN, 2, 0, "silent"), (HEADSET, 1, 0, "wakes"), (MIC, 2, 2, "gives")
for way in ("gives", "refuses", "refuses later", "silent", "wakes"):
    devices = (IN_USE, 2, 2, way), (UMC_OUT, 0, 2, way), *OTHERS
    sys.modules["sounddevice"] = Sd(*devices)
    mic_setup.main(["confere"])
    sys.modules["sounddevice"] = Sd(*devices)
    report = mic_check.after_restart()
    print(way, report.summary, report.silent, report.stuck)
sys.modules["sounddevice"] = broken = Sd()
broken.query_devices = lambda: 1 / 0
print(mic_check.after_restart().summary)
