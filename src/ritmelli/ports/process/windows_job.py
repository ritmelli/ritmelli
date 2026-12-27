"""The job of Windows that holds a child and each program it runs, so they end together:
when the app ends the job, and when the handle of the job closes, which Windows does for
an app that was killed or crashed."""

import ctypes

PROCESS_TERMINATE_AND_SET_QUOTA = 0x101
EXTENDED_LIMITS = 9
EXTENDED_LIMITS_SIZE = 36
LIMIT_FLAGS = 4
KILL_ON_JOB_CLOSE = 0x2000
PROCESS_SUSPEND_RESUME = 0x800


class WindowsJob:
    """Its handle closes when nobody holds it."""

    def __init__(self, kernel: ctypes.CDLL, handle: int) -> None:
        self._kernel = kernel
        self.handle = ctypes.c_void_p(handle)

    def end(self) -> None:
        self._kernel.TerminateJobObject(self.handle, 1)

    def __del__(self) -> None:
        self._kernel.CloseHandle(self.handle)


def windows_job(pid: int) -> WindowsJob | None:
    """The job of a child that has just opened, or None when Windows refuses it. The
    limits are a JOBOBJECT_EXTENDED_LIMIT_INFORMATION, as numbers of 32 bits."""
    kernel = ctypes.WinDLL("kernel32")
    job = WindowsJob(kernel, kernel.CreateJobObjectW(None, None))
    limits = (ctypes.c_uint32 * EXTENDED_LIMITS_SIZE)()
    limits[LIMIT_FLAGS] = KILL_ON_JOB_CLOSE
    process = ctypes.c_void_p(
        kernel.OpenProcess(PROCESS_TERMINATE_AND_SET_QUOTA, False, pid)
    )
    held = kernel.SetInformationJobObject(
        job.handle, EXTENDED_LIMITS, limits, ctypes.sizeof(limits)
    ) and kernel.AssignProcessToJobObject(job.handle, process)
    kernel.CloseHandle(process)
    return job if held else None


def let_run(pid: int) -> None:
    """Starts a child that opened suspended. Popen closed the handle of its thread, so
    this goes by the process."""
    kernel = ctypes.WinDLL("kernel32")
    process = ctypes.c_void_p(kernel.OpenProcess(PROCESS_SUSPEND_RESUME, False, pid))
    status = ctypes.WinDLL("ntdll").NtResumeProcess(process)
    kernel.CloseHandle(process)
    if status < 0:
        raise OSError(f"Windows kept the child suspended: {status & 0xFFFFFFFF:#x}")
