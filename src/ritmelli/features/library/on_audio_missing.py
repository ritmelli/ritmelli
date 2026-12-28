from dataclasses import replace

from ritmelli.features.library.ops.analysis_ended import (
    analysis_ended,
    failed_analysis_ended,
)
from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    if event.of.lane != "library.analyze":
        library, key = state[LibraryState], event.of.record
        kept = pending(library)
        ack = event.of.lane == f"library.ack:{key}"
        if ack and (old := kept.get(key)) and old.phase == "queued":
            del kept[key]
        return Outcome(state.put(replace(library, removed=tuple(kept.values()))))
    record = played(state, f"shelf:{event.of.record}")
    if record is None:
        return analysis_ended(state, event.of.record)
    if record.youtube_id is None:
        return failed_analysis_ended(state, record.id)
    resolve = Resolve(f"youtube:{record.youtube_id}", lane="library.analyze")
    return Outcome(state, effects=(resolve,))
