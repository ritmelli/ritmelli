from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_audio_found import audio_found
from ritmelli.features.library.on_file_released import file_released
from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.ops.let_go import Located, let_go
from ritmelli.features.library.restore import Restore
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.play_stream_test import on_top
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import AudioFound, DeleteAudio, FindAudio, SaveShelf
from ritmelli.testing import run

ONE = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, None, "2000-01-01T00:00:00")
TWO = Record("r2", "Two", 10.0, None, None, None, "2000-01-01T00:00:00")
THREE = Record("r3", "Three", 300.0, None, None, None, "2000-01-01T00:00:00")
LIBRARY = LibraryState(shelf=(ONE, TWO, THREE))
DECK = PlaybackState(
    Track("shelf:r1", "One"), "playing", on_top=(QuickSound("shelf:r2", "Two", 0),)
)
FIRST = Entry("q1", "shelf:r3", "Three")
SECOND = Entry("q2", "shelf:r1", "One")
QUEUE = QueueState(
    items=(FIRST, SECOND),
    shuffle=True,
    built_order=("q2", "q1"),
    history=(Track("shelf:r1", "One"), Track("shelf:r3", "Three")),
)
START = State().put(LIBRARY).put(DECK).put(QUEUE)
WAIT = Wait(KEPT_AFTER_DELETE, lane="library.removed:r1")


def test_only_the_deck_marks_the_video_of_the_deleted_record_as_played() -> None:
    idle = START.put(PlaybackState())
    shelf = (TWO, THREE)
    left = replace(
        QUEUE,
        items=(FIRST,),
        built_order=("q1",),
        history=(Track("shelf:r3", "Three"),),
    )
    played = replace(left, played=("youtube:aaaaaaaaaaa",))
    gone = Located(ONE, (), looking=1)
    library = LibraryState(shelf=shelf, removed=(gone,))
    assert run(START, Delete("r1")) == Outcome(
        START.put(replace(library, removed=(replace(gone, reading=True),))).put(played),
        effects=(FindAudio("r1"), SaveShelf(shelf), WAIT),
        events=(TempoAsked(),),
    )
    assert run(idle, Delete("r1")) == Outcome(
        idle.put(library).put(left),
        effects=(FindAudio("r1"), SaveShelf(shelf), WAIT),
        events=(TempoAsked(),),
    )
    finding, find = load(idle, Track("shelf:r1", "One"), 0.0, False)
    assert isinstance(find, FindAudio)
    gone = run(finding, Delete(ONE.id))
    quiet, _ = stopped(gone.state)
    found = AudioFound(FindAudio(ONE.id), "library/r1.webm")
    free = audio_found(quiet, found).state
    delete = DeleteAudio(ONE.id, False, lane=WAIT.lane)
    assert waited(free, Waited(WAIT, "now")).effects[0] == delete
    assert let_go(free).effects[0] == delete
    loading = play_stream(finding, AudioFound(find, found.stream))
    opened = run(loading.state, Delete(ONE.id))
    closing, _ = stopped(opened.state)
    busy = audio_found(closing, found).state
    assert waited(busy, Waited(WAIT, "now")).effects == (WAIT,)


def test_a_record_on_top_waits_for_the_sound_and_each_keeps_its_place() -> None:
    left = replace(
        QUEUE, items=(SECOND,), built_order=("q2",), history=(Track("shelf:r1", "One"),)
    )
    long = replace(TWO, duration=120.0, quick=True)
    start = LibraryState((ONE, long, THREE))
    found = AudioFound(FindAudio("r2"), "library/r2.webm")
    playing, sound = on_top(start, found)
    assert sound.seconds > WAIT.seconds
    removed = run(playing, Delete("r2"))
    gone = audio_found(removed.state, found).state
    pending = Located(long, ("r1",), (found.stream,), readers=(found.stream,))
    assert gone[LibraryState].removed == (pending,)
    timer = removed.effects[-1]
    assert isinstance(timer, Wait)
    assert timer == replace(WAIT, lane="library.removed:r2")
    retry = waited(gone, Waited(timer, "now"))
    assert retry.effects == (timer,)
    ended, _ = stopped(retry.state)
    quiet = file_released(ended, FileReleased(found.stream))
    deleted = DeleteAudio("r2", False, lane=timer.lane)
    assert waited(quiet.state, Waited(timer, "later")).effects[0] == deleted
    stopped_first, _ = stopped(gone)
    free = file_released(stopped_first, FileReleased(found.stream))
    restored = run(free.state, Restore(long.id))
    again, _ = on_top(restored.state, found)
    second = run(again, Delete(long.id))
    closing, _ = stopped(second.state)
    known = audio_found(closing, found).state
    busy = waited(known, Waited(timer, "now"))
    assert busy.effects == (timer,)
    released = file_released(busy.state, FileReleased(found.stream))
    assert waited(released.state, Waited(timer, "later")).effects[0] == deleted
    third = replace(WAIT, lane="library.removed:r3")
    last = Located(THREE, ("r1", "r2"), looking=1)
    off_both = LibraryState((ONE, TWO), removed=(last,))
    assert run(START, Delete("r3")) == Outcome(
        START.put(off_both).put(left),
        effects=(FindAudio("r3"), SaveShelf((ONE, TWO)), third),
        events=(NextChanged(), TempoAsked()),
    )


def test_a_record_off_the_shelf_or_a_shelf_file_that_did_not_open_refuses() -> None:
    closing = START.put(WindowState(closing=True))
    assert run(closing, Delete("r1")).rejected == Rejected("delete.closing")
    blocked = START.put(replace(LIBRARY, unread=("library/shelf.json",)))
    assert run(START, Delete("r4")) == Outcome(
        START, rejected=Rejected("library.missing")
    )
    assert run(blocked, Delete("r1")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
