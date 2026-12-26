from dataclasses import replace

from ritmelli.audio.effects import DeckEnded, DeckStarted, LoadDeck, Plan, ReadPosition
from ritmelli.features.autoplay.ops.ask_similar import ask_similar
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import (
    Download,
    LibraryState,
    Record,
    Tempo,
    VideoLoudness,
)
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.stopped_test import STOP
from ritmelli.features.playback.state import Anchor, PlaybackState, QuickSound, Track
from ritmelli.features.queue.on_audio_found import audio_found
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.skip import Skip, Stopped
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, DeckChanged, TransitionState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Hit, Resolve, Resolved, ResolveFailed, Similar
from ritmelli.storage.effects import AudioFound, FindAudio
from ritmelli.testing import run

MOVED = (DeckChanged(moved=True),)
SIMILAR = Similar(Hit("mock:two", "Two", 180.0, None, None), "song")
OLD = "youtube:aaaaaaaaaaa"
TEMPO = Tempo(120.0, 120.0)
MINE = Entry(
    "q1",
    "youtube:bbbbbbbbbbb",
    "Mine",
    200.0,
    "Channel",
    "mine.jpg",
    tempo=TEMPO,
    from_youtube=True,
)
SHELF = Entry("q1", "shelf:r1", "Record", 200.0)
ANOTHER = Entry("q1", "youtube:ccccccccccc", "Another", similar=True, seed_title="Old")
LOAD = Resolve(MINE.ref, lane="deck.load")
FOUND = Resolved(LOAD, "memory:mine", "bbbbbbbbbbb", 200.0)
PLAN = Plan(True, 180, 0, 8, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)
FAILED = Message("queue.play_failed", {"title": "Two"}, "Could not play Two.")


def _next_to(entry: Entry, /) -> State:
    horn, gone = QuickSound("shelf:r1", "Horn", 0), "youtube:ggggggggggg"
    deck = PlaybackState(
        Track(OLD, "Old", 200.0, video="aaaaaaaaaaa"),
        "playing",
        anchor=Anchor(0, 0.0),
        on_top=(horn,),
        next_play=1,
    )
    queue = QueueState((entry,), shuffle=True, built_order=("q1",), next_qid=2, seed=5)
    autoplay = AutoplayState(
        refused=(gone, SIMILAR.hit.ref),
        left_out_songs=("gone song",),
        found=(SIMILAR,),
        found_of=OLD,
        last_similar=gone,
        analyzed=(VideoTempo(OLD, TEMPO),),
        analyzing=gone,
        analyzing_duration=180.0,
        looked_up=(VideoAlbumTrack(gone, None),),
        looking_up=(gone,),
        failed_lookups=(SIMILAR,),
        settled=True,
        counted=OLD,
        seed_title="Old",
    )
    saving = Download(MINE.ref, "download", "M", "running", 0.5, None, None, False, 0.0)
    library = LibraryState(
        shelf=(Record("r1", "Record", 200.0, None, None, None, ""),),
        downloads=(saving,),
        unread=("r1",),
        listen_ref=OLD,
        listen_from=9.0,
        listen_left=30.0,
        analyzed=("r1",),
        analyzing="r1",
        loudness=(VideoLoudness(OLD, -9.0),),
        youtube_down=True,
        channels_asked=(gone,),
    )
    armed = Armed(entry, PLAN)
    crossing = TransitionState(PLAN, PLAN, "armed", "q1", armed, "asked")
    state = State().put(deck).put(queue).put(autoplay).put(library).put(crossing)
    return run(state, Skip()).state


def _loads(entry: Entry, /) -> tuple[State, LoadDeck]:
    pressed, video = _next_to(entry), entry.ref.removeprefix("youtube:")
    if entry is SHELF:
        found = AudioFound(FindAudio("r1", lane="deck.load"), "file:r1")
        sent = audio_found(pressed, found)
    else:
        of = Resolve(entry.ref, lane="deck.load", similar=entry.similar)
        sent = resolved(pressed, Resolved(of, "memory:one", video, 200.0))
    assert isinstance(sent.reply_on, LoadDeck)
    return sent.state, sent.reply_on


def _plays(entry: Entry, /) -> State:
    sent, load = _loads(entry)
    done = deck_started(sent, DeckStarted(load, 9, 0.0)).state
    return ask_similar(order_by_tempo(done).state).state


def _off(state: State, /) -> State:
    return state.put(replace(state[AutoplayState], on=False))


def test_the_first_entry_loads_with_repeat_off_and_the_track_goes_to_history() -> None:
    zero = Track("mock:zero", "Zero")
    q1, q2 = Entry("q1", "mock:one", "One"), Entry("q2", "mock:two", "Two")
    deck = PlaybackState(track=zero, status="playing", repeat=True)
    start = State().put(QueueState(items=(q1, q2))).put(deck)
    assert run(start, Skip()) == Outcome(
        State()
        .put(QueueState(items=(q2,), history=(zero,)))
        .put(
            PlaybackState(
                Track("mock:one", "One"),
                "loading",
                anchor=Anchor(0, 0.0),
                starting=True,
            )
        ),
        effects=(ReadPosition("save:mock:zero"),),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )


def test_an_empty_queue_stops_the_deck_and_a_second_or_late_skip_refuses() -> None:
    zero = Track("mock:zero", "Zero")
    at = Anchor(0, 42.0)
    loading = PlaybackState(zero, "loading", repeat=True, anchor=at, starting=True)
    off = AutoplayState(on=False, found=(SIMILAR,), asking_similar=True)
    stop = run(State().put(loading).put(off), Skip())
    assert stop == Outcome(
        State().put(QueueState(history=(zero,))).put(PlaybackState()).put(off),
        effects=STOP,
        events=MOVED,
        result=Stopped(stopped=True),
    )
    assert run(stop.state, Skip()) == Outcome(
        stop.state, rejected=Rejected("queue.empty")
    )
    playing = State().put(PlaybackState(zero, "playing"))
    assert run(playing, Skip()).effects[0] == ReadPosition("save:mock:zero")
    starved = State().put(PlaybackState(zero, "loading"))
    assert run(starved, Skip()) == run(playing, Skip())
    sent, load = _loads(MINE)
    assert run(_off(sent), Skip()).result == Stopped(stopped=True)
    refused = resolve_failed(_next_to(MINE), ResolveFailed(LOAD, "403")).state
    held, _ = paused(refused)
    assert run(_off(held), Skip()).result == Stopped(stopped=True)
    assert run(_off(_next_to(ANOTHER)), Skip()).result == Stopped(stopped=True)
    assert run(_off(_next_to(SHELF)), Skip()).result == Stopped(stopped=True)
    plays = _plays(MINE)
    assert run(plays, Skip()).result == Stopped(stopped=True)
    held, _ = paused(plays)
    assert run(held, Skip()).result == Stopped(stopped=True)
    dropped = deck_ended(plays, DeckEnded(load, 99, 50.0)).state
    assert run(dropped, Skip()).result == Stopped(stopped=True)
    waits = resolve_failed(dropped, ResolveFailed(LOAD, "timed out")).state
    assert run(waits, Skip()).result == Stopped(stopped=True)
    again = resolved(dropped, FOUND).state
    assert run(again, Skip()).result == Stopped(stopped=True)
    ended = deck_ended(plays, DeckEnded(load, 99, 200.0)).state
    assert run(ended, Skip()).result == Stopped(stopped=True)
    assert run(_plays(SHELF), Skip()).result == Stopped(stopped=True)
    another = _plays(ANOTHER)
    looping = replace(another[PlaybackState], error=FAILED, repeat=True, gain_db=-3.0)
    settled = replace(another[AutoplayState], settled=True)
    another = another.put(looping).put(settled)
    assert run(another, Skip()).result == Stopped(stopped=True)
    late = playing.put(WindowState(closing=True))
    assert run(late, Skip()) == Outcome(late, rejected=Rejected("queue.closing"))
    late = late.put(loading)
    assert run(late, Skip()) == Outcome(late, rejected=Rejected("queue.closing"))


def test_a_skip_forgets_a_dropped_stream_and_a_second_one_keeps_what_loads() -> None:
    dropped = Track("youtube:aaaaaaaaaaa", "Dropped", 300.0)
    q1 = Entry("q1", "mock:one", "One")
    queue = QueueState(items=(q1,), retrying=dropped.ref, retries=1)
    deck = PlaybackState(dropped, "loading", anchor=Anchor(0, 200.0), starting=True)
    one = Track("mock:one", "One")
    loading = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(dropped,), played=(dropped.ref,))
    first = run(State().put(queue).put(deck), Skip())
    assert first == Outcome(
        State().put(left).put(loading),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )
    kept = Stopped(stopped=False)
    assert run(first.state, Skip()) == Outcome(first.state, result=kept)
    shelf = replace(loading, track=Track("shelf:r1", "Shelf"), status="paused")
    waits = first.state.put(shelf)
    assert run(waits, Skip()) == Outcome(waits, result=kept)
    ref = "youtube:bbbbbbbbbbb"
    far = PlaybackState(
        Track(ref, "Far", 300.0, similar=True),
        "loading",
        error=FAILED,
        repeat=True,
        anchor=Anchor(0, 42.0),
        on_top=(QuickSound("mock:horn", "Horn", 0),),
        starting=True,
        load_sent=True,
    )
    saving = Download(ref, "download", "Far", "running", 0.5, None, None, True, 0.0)
    filling = AutoplayState(found=(SIMILAR,), found_of=ref, asking_similar=True)
    sent = State().put(QueueState(shuffle=True)).put(far).put(filling)
    sent = sent.put(LibraryState(downloads=(saving,)))
    assert run(sent, Skip()) == Outcome(sent, result=kept)
    pressed = _next_to(MINE)
    assert run(pressed, Skip()) == Outcome(pressed, result=kept)
    found = resolved(pressed, FOUND).state
    assert run(found, Skip()) == Outcome(found, result=kept)
    refused = resolve_failed(pressed, ResolveFailed(LOAD, "403")).state
    assert refused[PlaybackState].error
    assert run(refused, Skip()) == Outcome(refused, result=kept)
    held, _ = paused(refused)
    assert run(held, Skip()) == Outcome(held, result=kept)
    another = _next_to(ANOTHER)
    assert run(another, Skip()) == Outcome(another, result=kept)
    record = _next_to(SHELF)
    assert run(record, Skip()) == Outcome(record, result=kept)
    went = went_on(State().put(QueueState((MINE,))))
    assert went and run(went.state, Skip()) == Outcome(went.state, result=kept)
    more = first.state.put(replace(left, items=(Entry("q2", "mock:two", "Two"),)))
    assert run(more, Skip()).reply_on == Resolve("mock:two", lane="deck.load")
    alone = State().put(replace(queue, items=())).put(deck)
    assert run(alone, Skip()).result == Stopped(stopped=True)
