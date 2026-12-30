from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed_test import TWO as OTHER
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.storage.effects import AudioMissing, FindAudio

LINK = "https://example.com/two"
RECORD = Record("two~1", "Two", 180.0, "two~1", None, None, "2026-01-01", link=LINK)
HEAD = Entry("q5", "shelf:two~1", "Mine", 180.0)
ASKED = Resolve(f"youtube:{LINK}", lane="transition.next")
START = (
    State()
    .put(LibraryState(shelf=(RECORD,)))
    .put(PlaybackState(ONE, "playing"))
    .put(QueueState(items=(HEAD, OTHER)))
    .put(TransitionState(stage="finding", qid="q5"))
)
DUE = START.put(TransitionState(stage="due"))


def test_the_next_song_with_no_file_asks_for_its_link_and_the_queue_stays() -> None:
    missing = AudioMissing(FindAudio("two~1", lane="transition.next"))
    assert audio_missing(START, missing) == Outcome(START, effects=(ASKED,))


def test_the_stream_of_the_link_prepares_the_entry_of_the_record() -> None:
    load = LoadDeck("https://a", 0.0, False, None, "youtube:two~1")
    preparing = PrepareTransition(load, lane="transition.plan")
    planning = START.put(TransitionState(stage="planning", qid="q5"))
    done = resolved(START, Resolved(ASKED, "https://a", "two~1"))
    assert done == Outcome(planning, effects=(preparing,))


def test_a_link_that_gives_another_song_leaves_the_next_with_no_transition() -> None:
    assert resolved(START, Resolved(ASKED, "https://b", "other")) == Outcome(DUE)


def test_a_failed_link_is_asked_again_as_the_video_of_a_record_is() -> None:
    left = replace(ASKED, attempt=2, until=15.0)
    tried = ResolveFailed(ASKED, "timed out", left)
    assert resolve_failed(START, tried) == Outcome(START, reply_on=left)
    again = Wait(20.0, lane="transition.again:mock:one q5 shelf:two~1")
    offline = replace(tried, again=None)
    assert resolve_failed(START, offline) == Outcome(DUE, effects=(again,))
