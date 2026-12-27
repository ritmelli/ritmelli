from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.enqueue import Enqueue, Queued
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

ID = "abcdefghijk"
VIDEO = "youtube:abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
PLAYING = State().put(PlaybackState(Track("mock:zero", "Zero"), "playing"))
ENQUEUE = Enqueue(youtube_id="abcdefghijk", title="X")


def test_a_video_off_the_shelf_asks_its_download_and_its_entry_holds_the_job() -> None:
    queued = QueueState(
        items=(Entry("q0", VIDEO, "X", None, None, THUMB, VIDEO, video=ID),), next_qid=1
    )
    assert run(PLAYING, ENQUEUE) == Outcome(
        PLAYING.put(queued),
        events=(DownloadAsked(VIDEO, "X"), NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )


def test_with_the_shelf_file_not_open_the_video_queues_and_asks_no_download() -> None:
    blocked = PLAYING.put(LibraryState(unread=("library/shelf.json",)))
    entry = Entry("q0", VIDEO, "X", thumb=THUMB, video=ID)
    queued = QueueState(items=(entry,), next_qid=1)
    assert run(blocked, ENQUEUE) == Outcome(
        blocked.put(queued),
        events=(NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )
