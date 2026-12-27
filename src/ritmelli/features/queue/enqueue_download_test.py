from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.enqueue import Enqueue, Queued
from ritmelli.features.queue.ops.spread_tempo_test import PLAN
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

VIDEO = "youtube:abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
PLAYING = State().put(PlaybackState(Track("mock:zero", "Zero"), "playing"))
ENQUEUE = Enqueue(youtube_id="abcdefghijk", title="X")


def test_choosing_an_armed_video_starts_its_download_and_keeps_its_qid() -> None:
    old = Entry("q2", VIDEO, "Similar", similar=True, pinned=True)
    link = "youtube:https://www.youtube.com/live/abcdefghijk"
    armed = Armed(replace(old, ref=link, video="abcdefghijk"), PLAN)
    start = PLAYING.put(TransitionState(PLAN, stage="armed", qid=old.qid, armed=armed))
    earlier = Entry("q1", VIDEO, "Earlier")
    queue = QueueState((old, earlier), next_qid=3)
    chosen = Entry("q2", VIDEO, "X", thumb=THUMB, job=VIDEO)
    added = run(start.put(queue), replace(ENQUEUE, next=True))
    assert added == Outcome(
        start.put(replace(queue, items=(chosen, earlier))),
        events=(DownloadAsked(VIDEO, "X"), NextChanged(swapped=True), TempoAsked()),
        result=Queued("q2", 1, playing=False),
    )
    left = start.put(replace(queue, items=(earlier,)))
    track = Track(VIDEO, "X", thumb=THUMB, video="abcdefghijk")
    assert take(added.state, armed.entry.qid) == (left, track)
    assert run(added.state, ENQUEUE).result == Queued("q3", 3, playing=False)
    clip = replace(old, ref="youtube:clip0000001")
    swapped = start.put(replace(start[TransitionState], armed=Armed(clip, PLAN)))
    album = run(swapped.put(queue), ENQUEUE)
    assert album.result == Queued("q3", 2, playing=False)
    assert album.state[QueueState].items == (earlier, replace(chosen, qid="q3"))


def test_with_the_shelf_file_not_open_the_video_queues_and_asks_no_download() -> None:
    blocked = PLAYING.put(LibraryState(unread=("library/shelf.json",)))
    queued = QueueState(items=(Entry("q0", VIDEO, "X", thumb=THUMB),), next_qid=1)
    assert run(blocked, ENQUEUE) == Outcome(
        blocked.put(queued),
        events=(NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )
