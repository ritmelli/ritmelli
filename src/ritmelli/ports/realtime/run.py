import ctypes
import sys
import time
from collections.abc import Callable

PROCESS_POWER_THROTTLING = 4
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1


def sound_thread() -> Callable[[], None]:
    winmm = ctypes.WinDLL("winmm")
    avrt = ctypes.WinDLL("avrt")
    winmm.timeBeginPeriod(1)
    task = ctypes.c_ulong()
    pro_audio = avrt.AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(task))

    def undo() -> None:
        avrt.AvRevertMmThreadCharacteristics(pro_audio)
        winmm.timeEndPeriod(1)

    return undo


def above_normal() -> None:
    import _winapi

    kernel = ctypes.WinDLL("kernel32")
    process = ctypes.c_void_p(_winapi.GetCurrentProcess())
    if kernel.GetPriorityClass(process) == _winapi.NORMAL_PRIORITY_CLASS:
        kernel.SetPriorityClass(process, _winapi.ABOVE_NORMAL_PRIORITY_CLASS)


def high_priority() -> None:
    import _winapi

    kernel = ctypes.WinDLL("kernel32")
    process = ctypes.c_void_p(_winapi.GetCurrentProcess())
    kernel.SetPriorityClass(process, _winapi.HIGH_PRIORITY_CLASS)
    eco_qos_off = (ctypes.c_ulong * 3)(
        PROCESS_POWER_THROTTLING_CURRENT_VERSION,
        PROCESS_POWER_THROTTLING_EXECUTION_SPEED,
    )
    size = ctypes.sizeof(eco_qos_off)
    kernel.SetProcessInformation(process, PROCESS_POWER_THROTTLING, eco_qos_off, size)


def awake() -> float:
    """The seconds the PC has been awake. In Windows, time.monotonic counts its sleep
    too."""
    if sys.platform != "win32":
        return time.monotonic()
    ticks = ctypes.c_ulonglong()
    ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(ticks))
    return ticks.value / 10_000_000


def trim_memory() -> None:
    import _winapi

    psapi = ctypes.WinDLL("psapi")
    psapi.EmptyWorkingSet(ctypes.c_void_p(_winapi.GetCurrentProcess()))
