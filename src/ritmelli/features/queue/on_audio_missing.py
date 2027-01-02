from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.stream_instead import stream_instead
from ritmelli.kernel import Outcome, State, on
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, _event: AudioMissing, /) -> Outcome[NowPlaying]:
    return stream_instead(state) or play_failed(state, "queue.audio_missing")
