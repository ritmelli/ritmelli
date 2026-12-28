from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_similar import ask_similar
from ritmelli.features.autoplay.state import AutoplayState, TempoAsked
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.enqueue import Enqueue, Queued
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.failed_in_a_row_test import LIVE
from ritmelli.features.queue.ops.spread_tempo_test import PLAN
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.testing import run

VIDEO = "youtube:abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"
PLAYING = State().put(PlaybackState(Track("mock:zero", "Zero"), "playing"))
ENQUEUE = Enqueue(youtube_id="abcdefghijk", title="X")


def test_a_video_off_the_shelf_asks_its_download_and_its_entry_holds_the_job() -> None:
    queued = QueueState(
        items=(Entry("q0", VIDEO, "X", thumb=THUMB, job=VIDEO),), next_qid=1
    )
    assert run(PLAYING, ENQUEUE) == Outcome(
        PLAYING.put(queued),
        events=(DownloadAsked(VIDEO, "X"), NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )
    live = run(AutoplayState(on=False), Enqueue(url=LIVE[8:])).state
    on = live.put(replace(live[AutoplayState], on=True))
    assert not ask_similar(on).effects
    song = Resolved(Resolve(LIVE), "stream", "abcdefghijk", title="Song Title")
    assert resolved(on, song).state[AutoplayState].seed_title == song.title
    old = Entry("q0", VIDEO, "Similar", similar=True, pinned=True)
    armed = Armed(replace(old, ref=LIVE, video="abcdefghijk"), PLAN)
    transition = TransitionState(PLAN, stage="armed", qid="q0", armed=armed)
    tail = Entry("q2", "mock:other", "Other", similar=True)
    start = PLAYING.put(replace(queued, items=(old, tail)))
    added = run(start.put(transition), ENQUEUE)
    assert added.state[QueueState] == replace(queued, items=(*queued.items, tail))
    assert added.events[1] == NextChanged(swapped=True)
    assert run(added.state, ENQUEUE).result == Queued("q1", 2, playing=False)
    clip = Armed(replace(old, ref="youtube:clip0000001"), PLAN)
    swapped = start.put(replace(transition, armed=clip))
    assert run(swapped, ENQUEUE).result == Queued("q1", 1, playing=False)
    chosen = run(swapped, Enqueue(youtube_id="clip0000001"))
    assert [e.ref for e in chosen.state[QueueState].items] == [clip.entry.ref, tail.ref]


def test_with_the_shelf_file_not_open_the_video_queues_and_asks_no_download() -> None:
    blocked = PLAYING.put(LibraryState(unread=("library/shelf.json",)))
    queued = QueueState(items=(Entry("q0", VIDEO, "X", thumb=THUMB),), next_qid=1)
    assert run(blocked, ENQUEUE) == Outcome(
        blocked.put(queued),
        events=(NextChanged(), TempoAsked()),
        result=Queued("q0", 1, playing=False),
    )
