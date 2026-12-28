from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.play import Play
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.playback.stop import Stop
from ritmelli.features.queue.state import DeckAsked, QueueState
from ritmelli.kernel import Message, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio
from ritmelli.testing import run


def stop_deck(state: State, /) -> State:
    return run(state, Stop()).state


def play_record(state: State, record: str, /) -> DeckAsked:
    (asked,) = run(state, Play(record)).events
    assert isinstance(asked, DeckAsked)
    return asked


def test_load_cuts_the_start_keeps_repeat_clears_error_and_gain_and_resolves() -> None:
    refused = Message("queue.play_failed", {}, "Could not play Two.")
    one = Track("mock:one", "One", 200.0)
    before = PlaybackState(error=refused, gain_db=9.0, load_sent=True)
    state, effect = load(State().put(before), one, 500.0, True)
    cut = Anchor(0, 199.95)
    assert state[PlaybackState] == PlaybackState(
        one, "loading", repeat=True, anchor=cut, starting=True
    )
    assert effect == Resolve("mock:one", lane="deck.load")
    waiting = State().put(before).put(QueueState(stopped_empty=True))
    loaded = load(waiting, one, 500.0, True)
    assert loaded == (state.put(QueueState()), effect)


def test_a_recommendation_prepares_audio_before_loading() -> None:
    track = Track("youtube:abcdefghijk", "One", similar=True)
    deck = PlaybackState(track, "loading", anchor=Anchor(0, 0.0), starting=True)
    assert load(State(), track, 0.0, False)[0] == State().put(deck)
    job = Download(track.ref, "download", "One", "running", 0.5, None, None, True, 0.0)
    other = replace(job, id="youtube:bbbbbbbbbbb")
    busy = State().put(LibraryState(downloads=(job, other)))
    fresh, effect = load(busy, track, 0.0, False)
    assert fresh[LibraryState].downloads == (replace(job, play=False), other)
    manual, _ = load(busy, replace(track, similar=False), 0.0, False)
    assert manual[LibraryState] == fresh[LibraryState]
    assert effect == Resolve(track.ref, lane="deck.load", similar=True)
    assert find_stream(track.ref, "transition.next", True, "mock:a") == Resolve(
        track.ref, lane="transition.next", similar=True, on_air="mock:a"
    )


def test_a_record_of_the_shelf_is_found_by_storage_and_never_resolved() -> None:
    _, effect = load(State(), Track("shelf:r1", "One"), 0.0, False)
    assert effect == FindAudio("r1", lane="deck.load")
