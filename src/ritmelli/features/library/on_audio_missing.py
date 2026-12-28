from ritmelli.features.library.ops.analysis_ended import (
    analysis_ended,
    failed_analysis_ended,
)
from ritmelli.features.library.ops.let_go import located
from ritmelli.features.library.ops.played import played
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    if event.of.lane != "library.analyze":
        return located(state, event.of)
    record = played(state, f"shelf:{event.of.record}")
    if record is None:
        return analysis_ended(state, event.of.record)
    if record.youtube_id is None:
        return failed_analysis_ended(state, record.id)
    resolve = Resolve(f"youtube:{record.youtube_id}", lane="library.analyze")
    return Outcome(state, effects=(resolve,))
