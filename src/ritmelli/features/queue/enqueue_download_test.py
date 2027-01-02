from ritmelli.audio.effects import DropTransition
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.enqueue import Enqueue, Queued
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

VIDEO = "youtube:abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
PLAYING = State().put(PlaybackState(Track("mock:zero", "Zero"), "playing"))
ENQUEUE = Enqueue(youtube_id="abcdefghijk", title="X")


def test_a_video_off_the_shelf_downloads_and_replaces_the_copy_that_mixes_next() -> (
    None
):
    copy = QueueState(items=(Entry("q3", VIDEO, "X", similar=True),))
    mixes = TransitionState(stage="planning", qid="q3")
    queued = QueueState(items=(Entry("q3", VIDEO, "X", thumb=THUMB, job=VIDEO),))
    assert run(PLAYING.put(copy).put(mixes), ENQUEUE) == Outcome(
        PLAYING.put(queued).put(TransitionState(stage="due")),
        effects=(DropTransition(),),
        events=(DownloadAsked(VIDEO, "X"), NextChanged(), TempoAsked()),
        result=Queued("q3", 1, playing=False),
    )


def test_with_the_shelf_file_not_open_the_video_queues_and_asks_no_download() -> None:
    blocked = PLAYING.put(LibraryState(unread=("library/shelf.json",)))
    queued = QueueState(items=(Entry("q0", VIDEO, "X", thumb=THUMB),), next_qid=1)
    assert run(blocked, ENQUEUE) == Outcome(
        blocked.put(queued),
        events=(NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )
