from dataclasses import replace

from ritmelli.audio.effects import LoadDeck
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.edit import Edit
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import DeleteAudio, SaveLoudness, SaveShelf
from ritmelli.testing import run

ADDED = "2000-01-01T00:00:00"
ONE = Record("r1", "One", 200.0, None, None, None, ADDED, lufs=-7.0)
TWO = Record("r2", "Two", 180.0, "dQw4w9WgXcQ", None, None, ADDED, lufs=-9.46)
VIDEO = "youtube:dQw4w9WgXcQ"
OTHER = VideoLoudness("youtube:zyxwvutsrqp", -12.0)
START = State().put(LibraryState(shelf=(ONE, TWO), loudness=(OTHER,)))
STREAM = Resolved(Resolve(VIDEO, lane="deck.load"), "https://e.com/2")
STAYS = Entry("q2", "shelf:r1", "One")


def test_the_video_of_a_deleted_record_loads_with_its_rounded_loudness() -> None:
    deleted = run(START, Delete("r2"))
    loading = PlaybackState(Track(VIDEO, "Two", channel="Vale"), "loading")
    deck = deleted.state.put(loading)
    load_deck = LoadDeck(STREAM.stream, 0.0, False, -9.5, lane="deck.load")
    told = deck.put(replace(loading, load_sent=True))
    assert play_stream(deck, STREAM) == Outcome(told, reply_on=load_deck)
    loudness = SaveLoudness((OTHER, VideoLoudness(VIDEO, -9.5)))
    assert deleted.effects == (SaveShelf((ONE,)), DeleteAudio("r2", False), loudness)


def test_a_record_with_no_youtube_video_leaves_no_loudness() -> None:
    deleted = run(START, Delete("r1"))
    assert deleted.effects == (SaveShelf((TWO,)), DeleteAudio("r1", False))


def test_a_deleted_record_takes_its_video_out_of_the_queue_and_the_history() -> None:
    similar = Entry("q3", VIDEO, "Two", similar=True)
    items = (Entry("q1", "shelf:r2", "Two"), STAYS, similar)
    history = (Track(VIDEO, "Two"), Track(STAYS.ref, "One"), Track("shelf:r2", "Two"))
    order = ("q3", "q2", "q1")
    queue = QueueState(items, shuffle=True, built_order=order, history=history)
    left = run(START.put(queue), Delete("r2")).state[QueueState]
    kept = QueueState(
        (STAYS,), shuffle=True, built_order=("q2",), history=(history[1],)
    )
    assert left == kept

    head, track = Entry("q1", GOT.id, LINKED.title), Track(GOT.id, LINKED.title)
    linked = LibraryState(shelf=(ONE, LINKED), downloads=(GOT,))
    deck = PlaybackState(track, "playing")
    prepared = (
        State().put(linked).put(deck).put(TransitionState(stage="planning", qid="q1"))
    )
    queued = prepared.put(QueueState(items=(head, STAYS), history=(track,)))
    renamed = run(queued, Edit(LINKED.id, title="New")).state
    assert renamed[PlaybackState].track == replace(track, title="New")
    assert renamed[QueueState].items == (replace(head, title="New"), STAYS)
    deleted = run(renamed, Delete(LINKED.id))
    assert deleted.state[QueueState] == QueueState(items=(STAYS,))
    assert deleted.state[PlaybackState] == renamed[PlaybackState]
    assert NextChanged() in deleted.events
