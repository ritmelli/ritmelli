from dataclasses import replace

from ritmelli.audio.effects import DeckStarted, LoadDeck, ReadPosition, SeekDeck
from ritmelli.features.library.ops.download_test import retried_link
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.features.playback.ops.load_test import play_record, stop_deck
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
from ritmelli.features.queue.ops.went_back import WentBack
from ritmelli.features.queue.previous import Previous
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import AudioMissing, FindAudio
from ritmelli.testing import run

ONE = Track("mock:one", "One")
TWO = Track("mock:two", "Two", tempo=Tempo(127.46, None))
LOADING = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
RESOLVE = Resolve("mock:one", lane="deck.load")
MOVED = (DeckChanged(moved=True),)


def test_an_empty_deck_plays_the_last_record_or_refuses_with_none_or_closing() -> None:
    refused = Rejected("queue.no_previous")
    assert run(State(), Previous()) == Outcome(State(), rejected=refused)
    stopped = (
        State()
        .put(QueueState(history=(ONE,)))
        .put(PlaybackState(anchor=Anchor(0, 60.0)))
    )
    previous = Outcome(
        State().put(QueueState()).put(LOADING),
        effects=(RESOLVE,),
        events=MOVED,
        result=WentBack("previous"),
    )
    assert run(stopped, Previous()) == previous
    assert run(stopped, Previous(track=True)) == previous
    shelf = State().put(LibraryState(shelf=(LINKED,), downloads=(GOT,)))
    asked = play_record(shelf, LINKED.id)
    assert asked.track.video == LINK
    loading = deck_asked(shelf, asked)
    find = FindAudio(LINKED.id, lane="deck.load")
    assert loading.effects == (find,)
    stream = audio_missing(loading.state, AudioMissing(find))
    link = Resolve(GOT.id, lane="deck.load")
    assert stream.reply_on == link
    retained = loading.state.put(LibraryState((LINKED,)))
    assert audio_missing(retained, AudioMissing(find)).reply_on == link
    direct = State().put(LibraryState((replace(LINKED, youtube_id=LINK),)))
    deck = direct.put(PlaybackState(Track(asked.track.ref, "Three")))
    assert audio_missing(deck, AudioMissing(find)).reply_on == link
    sent = resolved(stream.state, Resolved(link, LINK, LINKED.youtube_id))
    assert isinstance(sent.reply_on, LoadDeck)
    playing = deck_started(sent.state, DeckStarted(sent.reply_on, 1, 0.0))
    history = sent.state.put(QueueState(history=(ONE,)))
    queued = run(history, Previous(track=True)).state
    assert run(retried_link(queued)[1], Skip()).reply_on == find
    left = stop_deck(playing.state)
    assert left[QueueState].history == (asked.track,)
    failed, moved = retried_link(left)
    back = run(failed, Previous())
    assert back.effects == (find,)
    assert audio_missing(back.state, AudioMissing(find)).reply_on == link
    back = run(moved, Previous())
    assert back.effects == (find,)
    missing = audio_missing(back.state, AudioMissing(find))
    assert missing.rejected == Rejected("queue.audio_missing", title=LINKED.title)
    assert missing.reply_on is None
    closing = stopped.put(WindowState(closing=True))
    late = Rejected("queue.closing")
    assert run(closing, Previous()) == Outcome(closing, rejected=late)


def test_a_record_on_the_deck_reads_its_second_or_with_no_history_starts_over() -> None:
    playing = State().put(QueueState(history=(ONE,))).put(PlaybackState(TWO, "playing"))
    assert run(playing, Previous()) == Outcome(
        playing, reply_on=ReadPosition("mock:two")
    )
    assert run(playing, Previous(track=True)) == Outcome(
        playing, reply_on=ReadPosition("track:mock:two")
    )
    ended = State().put(PlaybackState(TWO, "ended"))
    assert run(ended, Previous(track=True)) == Outcome(
        ended, rejected=Rejected("queue.no_previous")
    )
    assert run(ended, Previous()) == Outcome(
        State().put(PlaybackState(TWO, "playing")),
        effects=(SeekDeck(0.0),),
        result=WentBack("start"),
    )


def test_while_it_loads_it_goes_back_up_to_3_s_and_otherwise_starts_over() -> None:
    history = QueueState(history=(ONE,))
    two = PlaybackState(TWO, "loading", anchor=Anchor(0, 3.0), starting=True)
    back = Entry("q0", "mock:two", "Two", tempo=TWO.tempo)
    queue = QueueState(items=(back,), next_qid=1)
    previous = Outcome(
        State().put(queue).put(LOADING),
        effects=(RESOLVE,),
        events=MOVED,
        result=WentBack("previous"),
    )
    assert run(State().put(history).put(two), Previous()) == previous
    held = replace(two, status="paused", anchor=Anchor(0, 30.0))
    assert run(State().put(history).put(held), Previous(track=True)) == previous
    loading = State().put(two)
    assert run(loading, Previous(track=True)) == Outcome(
        loading, rejected=Rejected("queue.no_previous")
    )
    for load_sent in (False, True):
        effects = (SeekDeck(0.0),) if load_sent else ()
        for start in (State().put(history).put(held), State().put(two)):
            deck = replace(start[PlaybackState], load_sent=load_sent)
            rewound = replace(deck, anchor=Anchor(0, 0.0))
            assert run(start.put(deck), Previous()) == Outcome(
                start.put(rewound), effects=effects, result=WentBack("start")
            )
