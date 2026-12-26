"""What the mic setup left: which filter DLL is installed, and on how many microphones.
The version of the app does not say which: a setup replaces the DLL only when its
sources change. Of the microphones and their effects only counts are told, never a name
or an id."""

from contextlib import suppress
from functools import lru_cache

from ritmelli.diagnostics import calls
from ritmelli.kernel.codec import Json
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.dll_identity import identity
from ritmelli.machine.installed import FILTER_DLL


@lru_cache(maxsize=1)
def _tell(_opening: Opening, debug_id: str | None, /, **numbers: int) -> None:
    """The cache holds only what was told last, so an equal turn tells nothing, and
    what comes back after a change is told again."""
    calls.reason("filter.installed", debug_id, **numbers)


@reads("filter_state")
def filter_state(opening: Opening, _bookmark: Json, /) -> None:
    """It tells when the app opens, and at each turn that finds another DLL or count: a
    turn can fall inside a mic setup, and the next one puts it right. It keeps no
    bookmark, since a report has the numbers of the open run. With no DLL, or a damaged
    one, only the counts are told. A microphone that Windows refuses is not counted. A
    count of effects or of hosts is left out when it refuses one, or when `has_filter`
    breaks on a list of another type. With no folder of the filter, nothing is told."""
    dll = opening.app / FILTER_DLL
    if not dll.parent.is_dir():
        return
    found = identity(dll) if dll.exists() else None
    numbers = {"stamp": found.stamp, "size": found.size} if found else {}
    active = [endpoint for endpoint, *_ in mic_slots.microphones(active_only=True)]
    numbers["microphones"] = len(active)
    with suppress(OSError, TypeError):
        vendor = [mic_slots.vendor_effects(endpoint) for endpoint in active]
        numbers["with_vendor_efx"] = sum(efx for efx, _ in vendor)
        numbers["with_vendor_mfx"] = sum(mfx for _, mfx in vendor)
        numbers["with_filter"] = sum(map(mic_slots.has_filter, active))
    with suppress(OSError):
        numbers["hosts"] = mic_slots.hosts_in_use()
    _tell(opening, found.debug_id if found else None, **numbers)
