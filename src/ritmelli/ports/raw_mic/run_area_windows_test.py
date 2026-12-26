import ctypes
import os
import sys
import time
import uuid

import pytest

from ritmelli.machine.filter_dll import POWERSHELL
from ritmelli.machine.installed import system32
from ritmelli.ports.process.run import run
from ritmelli.ports.raw_mic.run import trusted
from ritmelli.ports.shared_memory.run import open_read_only

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true",
    reason="it takes an administrator of Windows, and makes a scheduled task",
)

SIZE = 4096
WAIT_S = 20.0
SE_RESTORE_PRIVILEGE = 18
RULES = "D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GR;;;AU)"
START = rf"""
$ErrorActionPreference = 'Stop'
$make = @'
$rules = New-Object IO.MemoryMappedFiles.MemoryMappedFileSecurity;
$rules.SetSecurityDescriptorSddlForm('{RULES}');
$map = [IO.MemoryMappedFiles.MemoryMappedFile]::CreateNew(
  'Global\NAME', {SIZE}, 'ReadWrite', 'None', $rules, 'None');
Start-Sleep 60
'@
$does = New-ScheduledTaskAction powershell.exe "-NoProfile -Command $make"
$who = New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount
Register-ScheduledTask NAME -Action $does -Principal $who | Start-ScheduledTask
"""
REMOVE = """
Stop-ScheduledTask NAME
Unregister-ScheduledTask NAME -Confirm:$false
if (Get-ScheduledTask NAME*) { exit 3 }
exit 0
"""


def powershell(script: str) -> None:
    code, out = run([system32(POWERSHELL), "-NoProfile", "-Command", script], WAIT_S)
    assert code == 0, out


def trusts(rules: str) -> bool:
    """Of a map made here with these rules, whose owner is this account when they name
    none. Nothing stays open."""
    import _winapi

    name = rf"Local\RitmelliTest{uuid.uuid4().hex}"
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    attributes, was = (ctypes.c_void_p * 3)(24), ctypes.c_byte()
    parse = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    assert parse(rules, 1, ctypes.byref(attributes, 8), None)
    allow, given = (
        ctypes.WinDLL("ntdll").RtlAdjustPrivilege,
        ctypes.addressof(attributes),
    )
    assert allow(SE_RESTORE_PRIVILEGE, True, False, ctypes.byref(was)) == 0
    writes = _winapi.PAGE_READWRITE
    handle = _winapi.CreateFileMapping(-1, given, writes, 0, SIZE, name)
    allow(SE_RESTORE_PRIVILEGE, was, False, ctypes.byref(was))
    kernel.LocalFree(ctypes.c_void_p(attributes[1]))
    area = trusted(name, SIZE)
    if area is not None:
        area.close()
    _winapi.CloseHandle(handle)
    assert open_read_only(name, SIZE) is None
    return area is not None


def test_only_an_area_that_windows_made_and_keeps_from_this_account_is_trusted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import _winapi

    opens = _winapi.OpenFileMapping

    def short_of_memory(access: int, inherit: bool, name: str) -> int:
        if access == _winapi.FILE_MAP_WRITE and not inherit:
            raise ctypes.WinError(8)
        return opens(access, inherit, name)

    assert trusts(f"O:SY{RULES}")
    assert trusts(f"O:LS{RULES}")
    assert not trusts(f"O:NS{RULES}")
    assert not trusts(RULES)
    assert not trusts(f"O:LS{RULES.replace('GR', 'GRGW')}")
    monkeypatch.setattr(_winapi, "OpenFileMapping", short_of_memory)
    assert not trusts(f"O:LS{RULES}")


@pytest.mark.timeout(70)
def test_an_area_that_the_local_service_makes_is_trusted() -> None:
    name = f"RitmelliTest{uuid.uuid4().hex}"
    assert trusted(rf"Global\{name}", SIZE) is None
    try:
        powershell(START.replace("NAME", name))
        deadline = time.monotonic() + WAIT_S
        while (area := trusted(rf"Global\{name}", SIZE)) is None:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        area.close()
    finally:
        powershell(REMOVE.replace("NAME", name))
