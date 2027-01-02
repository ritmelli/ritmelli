"""Runs a script without the privileges that let an administrator go past the access of a folder."""
import ctypes, runpy, subprocess, sys
from ctypes import wintypes as w


class Luid(ctypes.Structure):
    _fields_ = [("low", w.DWORD), ("high", w.LONG)]


class Privileges(ctypes.Structure):
    _fields_ = [("count", w.DWORD), ("luid", Luid), ("attributes", w.DWORD)]


def shown(when):
    lines = subprocess.run(["whoami", "/priv"], capture_output=True, text=True).stdout.splitlines()
    print(when, [" ".join(line.split()) for line in lines if line.startswith(("SeBackup", "SeRestore"))], flush=True)


shown("before:")
api, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
kernel.GetCurrentProcess.restype = w.HANDLE
api.OpenProcessToken.argtypes = (w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
api.LookupPrivilegeValueW.argtypes = (w.LPCWSTR, w.LPCWSTR, ctypes.POINTER(Luid))
api.AdjustTokenPrivileges.argtypes = (w.HANDLE, w.BOOL, ctypes.POINTER(Privileges), w.DWORD, ctypes.c_void_p, ctypes.c_void_p)
token = w.HANDLE()
assert api.OpenProcessToken(kernel.GetCurrentProcess(), 0x28, ctypes.byref(token))
for name in ("SeBackupPrivilege", "SeRestorePrivilege"):
    luid = Luid()
    assert api.LookupPrivilegeValueW(None, name, ctypes.byref(luid))
    given = Privileges(1, luid, 0x4)
    assert api.AdjustTokenPrivileges(token, False, ctypes.byref(given), 0, None, None)
shown("after:")
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
