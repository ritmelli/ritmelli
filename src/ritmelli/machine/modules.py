"""The modules whose name may leave the PC when a native crash is in one of them. The
name of any other tells which programs the person has. The folder of the app is no list
of ours: another program can leave a DLL there."""

import contextlib
import sys
from pathlib import Path

OF_WINDOWS = (
    "ntdll.dll kernel32.dll kernelbase.dll ucrtbase.dll msvcrt.dll msvcp_win.dll"
    " combase.dll ole32.dll rpcrt4.dll audiodg.exe audioeng.dll audiokse.dll"
    " audioses.dll mmdevapi.dll avrt.dll ksuser.dll winmm.dll wdmaud.drv dsound.dll"
    " wmalfxgfxdsp.dll"
).split()


def public_name(name: str, /) -> str | None:
    """The name in lower case, as Windows takes no notice of case, or None for a module
    that is not public. While the list of the setup cannot be read, and in the source,
    which has none, only those of Windows are."""
    public = {*OF_WINDOWS}
    shipped = Path(sys.executable).parent / "_internal" / "modules.txt"
    with contextlib.suppress(OSError):
        public.update(shipped.read_text("ascii", "replace").lower().splitlines())
    name = name.lower()
    return name if name in public else None
