"""The filter runs in the audio service, where it has no journal. What it does goes to a
log of its own, a line each, with the identifier of the microphone in some of them. This
counts the lines that say something failed, and takes only the error number of each."""

import re
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, follow, reads
from ritmelli.machine.installed import FILTER_LOG

FAILED = rb"hr=(0x[89a-f][0-9a-f]{7})"
SAYS: dict[LiteralString, re.Pattern[bytes]] = {
    "filter.no_ring": re.compile(rb"CreateFileMapping falhou: (0|[1-9]\d*)"),
    "filter.unknown_microphone": re.compile(rb"microfone \? \("),
    "filter.locked_without_ring": re.compile(rb"anel SEM, vaga"),
    "filter.no_effect_memory": re.compile(rb"efeito SEM MEMORIA \("),
    "filter.lock_failed": re.compile(rb"LockForProcess entrada: " + FAILED),
    "filter.vendor_effect_missing": re.compile(
        rb"sem o fabricante|nao foi criado: (0x[0-9a-f]{8})"
    ),
    "filter.vendor_effect_failed": re.compile(rb"fabricante " + FAILED),
    "filter.no_music_format": re.compile(rb"musica e efeito NAO"),
    "filter.not_created": re.compile(rb"CreateInstance: " + FAILED),
    "filter.loaded": re.compile(rb"carregada"),
}


@reads("filter_log")
def filter_log(opening: Opening, bookmark: Json, /) -> Json:
    """One line can say more than one failure. `filter.loaded` is none of them: a new
    process of the audio service has the filter. Of the error numbers of a failure, the
    last one goes with the count. The journal gets them once the whole log is read, so
    an app that closes in the middle tells nothing, and the next read counts it all."""
    log = opening.app / FILTER_LOG
    found = dict[LiteralString, dict[str, int]]()

    def count(lines: bytes) -> None:
        for code, says in SAYS.items():
            for said in says.finditer(lines):
                numbers = found.setdefault(code, {"count": 0})
                numbers["count"] += 1
                if said.lastindex:
                    numbers["winerror"] = int(said[1], 0)

    copy = log.with_name(f"{log.name}.1")
    kept = follow(log, copy, bookmark, opening.stopped, count)
    for code, numbers in found.items():
        diagnostics.reason(code, **numbers)
    return kept
