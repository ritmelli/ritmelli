"""What the mic setup left: which filter DLL is installed, and on how many microphones.
The version of the app does not say which: a setup replaces the DLL only when its
sources change. Of the microphones and their effects only counts are told, never a name
or an id."""

from functools import cache

from ritmelli.diagnostics import calls
from ritmelli.kernel.codec import Json
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.dll_identity import identity
from ritmelli.machine.installed import FILTER_DLL


@cache
def _tell(opening: Opening, /) -> None:
    """Runs once each time the app opens, or again after an error, which `cache` does
    not keep. With no DLL there, or a damaged one, only the counts are told."""
    dll = opening.app / FILTER_DLL
    found = identity(dll) if dll.exists() else None
    built = {"stamp": found.stamp, "size": found.size} if found else {}
    active = [endpoint for endpoint, *_ in mic_slots.microphones(active_only=True)]
    vendor = [mic_slots.vendor_effects(endpoint) for endpoint in active]
    calls.reason(
        "filter.installed",
        found.debug_id if found else None,
        **built,
        microphones=len(active),
        with_filter=sum(map(mic_slots.has_filter, active)),
        with_vendor_efx=sum(efx for efx, _ in vendor),
        with_vendor_mfx=sum(mfx for _, mfx in vendor),
        hosts=mic_slots.hosts_in_use(),
    )


@reads("filter_state")
def filter_state(opening: Opening, _bookmark: Json, /) -> None:
    """It keeps no bookmark: the numbers of a report are those of the run that is open,
    so each run tells them, also when nothing changed. An app with no folder of the
    filter next to it, such as one run from the source, tells nothing."""
    if (opening.app / FILTER_DLL).parent.is_dir():
        _tell(opening)
