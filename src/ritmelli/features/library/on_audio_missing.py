from ritmelli.features.library.ops.analysis_ended import (
    analysis_ended,
    failed_analysis_ended,
)
from ritmelli.features.library.ops.played import played
from ritmelli.features.queue.ops.as_stream import stream_ref
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    record = played(state, f"shelf:{event.of.record}")
    if record is None:
        return analysis_ended(state, event.of.record)
    target = stream_ref(state, f"shelf:{record.id}", f"youtube:{record.youtube_id}")
    if target is None:
        return failed_analysis_ended(state, record.id)
    resolve = Resolve(target, lane="library.analyze")
    return Outcome(state, effects=(resolve,))
