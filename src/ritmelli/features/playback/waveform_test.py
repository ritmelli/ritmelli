from ritmelli.audio.effects import AwaitWaveform, DrawWaveform
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.playback.waveform import Waveform
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import FindAudio
from ritmelli.testing import run

LINK = "youtube:https://www.youtube.com/live/abcdefghijk?si=x"


def test_a_record_of_the_shelf_finds_its_file_in_no_lane() -> None:
    find = FindAudio("r1")
    wait = AwaitWaveform(find, Waveform.TIMEOUT)
    assert run(State(), Waveform("shelf:r1", layout="phone")) == Outcome(
        State(), effects=(wait,), reply_on=find
    )


def test_a_stream_reads_its_kept_waveform_without_resolving() -> None:
    asked = DrawWaveform("youtube:dQw4w9WgXcQ", kept=True, wait=Waveform.TIMEOUT)
    assert run(State(), Waveform("youtube:dQw4w9WgXcQ")) == Outcome(
        State(), reply_on=asked
    )


def test_a_link_reads_its_kept_waveform_by_the_video_of_its_track() -> None:
    state = State().put(PlaybackState(Track(LINK, "Live", video="abcdefghijk")))
    asked = DrawWaveform("youtube:abcdefghijk", kept=True, wait=Waveform.TIMEOUT)
    assert run(state, Waveform(LINK, layout="phone")) == Outcome(state, reply_on=asked)
