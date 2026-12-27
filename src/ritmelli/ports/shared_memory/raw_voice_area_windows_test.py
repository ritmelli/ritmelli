import ctypes
import os
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ritmelli.audio.ring import Ring
from ritmelli.machine.filter_dll import POWERSHELL
from ritmelli.machine.installed import system32
from ritmelli.machine.protected_folder import LOCAL_SERVICE
from ritmelli.ports.process.run import run
from ritmelli.ports.shared_memory.raw_voice_area import AreaOpener, trusted
from ritmelli.ports.shared_memory.raw_voice_area_test import FakeArea
from ritmelli.ports.shared_memory.raw_voice_area_test import ring as ring
from ritmelli.ports.shared_memory.run import open_read_only

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true",
    reason="it takes an administrator of Windows, and makes a scheduled task",
)

SIZE = 4096
WAIT_S = 20.0
SE_RESTORE_PRIVILEGE = 18
RULES = "D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GR;;;AU)"
START = r"""
$ErrorActionPreference = 'Stop'
$runs = @'
$maps = [IO.MemoryMappedFiles.MemoryMappedFile];
try {{
  $area = $maps::OpenExisting('{area.map}').CreateViewAccessor();
  $area.Write(4, {area.version}); $area.Write(0, {area.magic})
}} catch {{
  $rules = New-Object IO.MemoryMappedFiles.MemoryMappedFileSecurity;
  $rules.SetSecurityDescriptorSddlForm('{rules}');
  $area = $maps::CreateNew(
    '{area.map}', {area.memory.size}, 'ReadWrite', 'None', $rules, 'None');
  Start-Sleep 60
}}
'@
$does = New-ScheduledTaskAction powershell.exe "-NoProfile -Command $runs"
$who = New-ScheduledTaskPrincipal -UserId '{sid}' -LogonType ServiceAccount
$twice = New-ScheduledTaskSettingsSet -MultipleInstances Parallel
Register-ScheduledTask {name} -Action $does -Principal $who -Settings $twice
Start-ScheduledTask {name}
"""
REMOVE = """
Stop-ScheduledTask {name}
Unregister-ScheduledTask {name} -Confirm:$false
exit @(Get-ScheduledTask {name}*).Count
"""


def powershell(script: str) -> None:
    code, out = run([system32(POWERSHELL), "-NoProfile", "-Command", script], WAIT_S)
    assert code == 0, out


def until[T](ask: Callable[[], T | None]) -> T:
    deadline = time.monotonic() + WAIT_S
    while (given := ask()) is None:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return given


def trusts(rules: str) -> bool:
    """Of a map made here. Rules that name no owner leave it to this account."""
    import _winapi

    name = rf"Local\RitmelliTest{uuid.uuid4().hex}"
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    attributes, was = (ctypes.c_void_p * 3)(24), ctypes.c_byte()
    parse = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    assert parse(rules, 1, ctypes.byref(attributes, 8), None)
    allow = ctypes.WinDLL("ntdll").RtlAdjustPrivilege
    assert allow(SE_RESTORE_PRIVILEGE, True, False, ctypes.byref(was)) == 0
    given, writes = ctypes.addressof(attributes), _winapi.PAGE_READWRITE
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


@pytest.mark.timeout(110)
def test_an_area_that_the_local_service_makes_opens_once_it_is_ready(
    ring: Ring, tmp_path: Path, recorded: list[dict[str, Any]]
) -> None:
    """The first run of the task makes the area, and the second one makes it ready."""
    name = f"RitmelliTest{uuid.uuid4().hex}"
    area = FakeArea(tmp_path, rf"Global\{name}")
    opener = AreaOpener(tmp_path)
    assert opener.open(ring) is None
    try:
        powershell(START.format(name=name, area=area, rules=RULES, sid=LOCAL_SERVICE))
        until(lambda: trusted(area.map, area.memory.size)).close()
        assert opener.open(ring) is None
        powershell(f"Start-ScheduledTask {name}")
        until(lambda: opener.open(ring))[1]()
    finally:
        powershell(REMOVE.format(name=name))
    assert recorded == []
