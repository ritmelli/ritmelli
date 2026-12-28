from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, TempoAsked, VideoTempo
from ritmelli.features.library.state import DownloadAsked, LibraryState, Record, Tempo
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.enqueue import Enqueue, Queued
from ritmelli.features.queue.ops.failed_in_a_row_test import LIVE
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.similar_list_test import listed
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.testing import run, sent

BPM = Tempo(127.46, None)
R0 = Record("r0", "Zero", None, None, None, None, "2026-01-01T00:00:00+00:00")
R1 = Record(
    "r1", "One", 180.0, "dQw4w9WgXcQ", "mock:cover", "Channel", R0.added, tempo=BPM
)
SHELVED = Entry("q0", "shelf:r1", "One", 180.0, "Channel", "mock:cover", tempo=BPM)
ALBUM = {"album_title": "Album", "album_artist": "Artist"}
ZERO = Track("mock:zero", "Zero")
Q1 = Entry("q1", "mock:one", "One")
S2 = Entry("q2", "mock:two", "Two", similar=True)
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
HTTP = "http://example.com/a.mp3"
HTTPS = "https://example.com/b.mp3"
VIDEO = "youtube:abcdefghijk"
THUMB = "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg"


def test_the_example_and_each_bad_target_or_duration_refuse_with_no_change() -> None:
    example = sent(Enqueue)
    refused = (
        (example, "not_on_shelf"),
        (Enqueue(), "nothing_to_queue"),
        (Enqueue(url="file:///x"), "bad_video"),
        (Enqueue(youtube_id="dQw4w9WgXcQ", duration=-1.0), "bad_duration"),
        (Enqueue(youtube_id="dQw4w9WgXcQ", duration=86400.5), "too_long"),
    )
    assert [run(State(), each) for each, _ in refused] == [
        Outcome(State(), rejected=Rejected(f"queue.{key}")) for _, key in refused
    ]


def test_a_video_on_the_shelf_goes_as_its_record_and_any_other_link_as_itself() -> None:
    deck = PlaybackState(ZERO, "playing")
    start = State().put(LibraryState(shelf=(R0, replace(R1, **ALBUM)))).put(deck)
    queued = start.put(QueueState(items=(Q1, S2), next_qid=5))
    entry = replace(SHELVED, qid="q5", **ALBUM)
    assert run(queued, Enqueue(id="r1")) == Outcome(
        queued.put(QueueState(items=(Q1, entry, S2), next_qid=6)),
        events=(TempoAsked(),),
        result=Queued("q5", 2, playing=False),
    )
    waits = QueueState(waiting=Waiting(ZERO, 30.0, 1))
    silent = start.put(replace(deck, status="loading")).put(waits)
    assert run(silent, Enqueue(id="r1")).result == Queued("q0", 1, playing=True)
    asked = (
        Enqueue(youtube_id="dQw4w9WgXcQ"),
        Enqueue(url="https://youtube.com/shorts/dQw4w9WgXcQ"),
        Enqueue(url="https://www.youtube.com/embed/dQw4w9WgXcQ"),
        Enqueue(url=WATCH),
        Enqueue(youtube_id="abcdefghijk", title="X", channel="C", thumb="T"),
        Enqueue(url=HTTP, duration=0.0),
        Enqueue(url=HTTPS, duration=86400.0),
    )
    heard = start.put(AutoplayState(analyzed=(VideoTempo(VIDEO, BPM),)))
    other = Entry("q2", "youtube:dQw4w9WgXcQ", "One", similar=True, pinned=True)
    pin = replace(other, qid="q1", ref=LIVE, video="abcdefghijk")
    moved = State().put(deck).put(QueueState((pin, other), next_qid=3))
    moved = moved.put(AutoplayState(found=(listed("abcdefghijk"),)))
    both = replace(R1, youtube_id="abcdefghijk"), replace(R0, youtube_id=R1.youtube_id)
    shelf = moved.put(LibraryState(both))
    routes = "?v= v/ watch?v= watch/?v= watch.php?v= watch_popup?v=".split()
    paths = (
        "watch#t=60&v=abcdefghijk watch?feature=share#t=60&v=abcdefghijk live/dQw4w9WgXcQ#/watch?rv=bbbbbbbbbbb&v=abcdefghijk "
        "watch?rv=dQw4w9WgXcQ&v=abcdefghijk watch?rv=https://youtu.be/dQw4w9WgXcQ&v=abcdefghijk "
        "live/abcdefghijk#/watch?rv=bbbbbbbbbbb live/abcdefghijk?si=share live/abcdefghijk?rv=dQw4w9WgXcQ e/abcdefghijk?si=share "
        "v/abcdefghijk&hl=en&fs=1 v/abcdefghijk;hl=en_US;fs=1 live/abcdefghijk#/playlist?v=dQw4w9WgXcQ "
        "shorts/abcdefghijk?version=3 embed/bbbbbbbbbbb#/watch?v=abcdefghijk "
        "#/e/abcdefghijk ?app=desktop#/v/abcdefghijk?rv=dQw4w9WgXcQ embed/abcdefghijk?rv=dQw4w9WgXcQ v/abcdefghijk?version=3"
    ).split()
    paths += [f"live/dQw4w9WgXcQ?next=HTTP://Mixed#/{r}abcdefghijk" for r in routes]
    first = Resolve(other.ref, similar=True, lane="deck.load")
    for site in ("www.youtube.com", "youtube.googleapis.com"):
        for path in paths:
            url = f"https://{site}/{path}"
            paste = Enqueue(url=url.replace("https:", "HTTPS:", 1))
            short = site == "www.youtube.com" and path.startswith(("embed", "shorts"))
            ref = VIDEO if short or "v=abcdefghijk" in url else f"youtube:{url}"
            one = went_ahead(run(moved, paste).state)
            assert one and one.reply_on == first
            two = went_ahead(one.state)
            assert two and two.reply_on == Resolve(ref, lane="deck.load")
            saved = run(shelf, paste).state[QueueState]
            assert saved.items == (other, replace(SHELVED, qid="q3"))
    assert [run(heard, each).state[QueueState].items for each in asked] == [
        (replace(SHELVED, **ALBUM),),
        (replace(SHELVED, **ALBUM),),
        (replace(SHELVED, **ALBUM),),
        (Entry("q0", VIDEO, WATCH, thumb=THUMB, job=VIDEO, tempo=BPM),),
        (Entry("q0", VIDEO, "X", None, "C", "T", VIDEO, tempo=BPM),),
        (Entry("q0", f"youtube:{HTTP}", HTTP, 0.0, job=f"youtube:{HTTP}"),),
        (Entry("q0", f"youtube:{HTTPS}", HTTPS, 86400.0, job=f"youtube:{HTTPS}"),),
    ]


def test_an_idle_or_ended_deck_plays_the_entry_now_unless_the_app_closes() -> None:
    queue = QueueState((Q1, S2), shuffle=True, built_order=("q1", "q2"), next_qid=3)
    video = Enqueue(youtube_id="abcdefghijk", title="X", duration=200.0)
    track = Track(VIDEO, "X", 200.0, thumb=THUMB, video="abcdefghijk")
    loading = PlaybackState(track, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(
        (Q1,), shuffle=True, built_order=("q1",), next_qid=4, seed=6912158355717386040
    )
    followed = AutoplayState(found_of=VIDEO, seed_title="X")
    assert run(queue, video) == Outcome(
        State().put(left).put(loading).put(followed),
        effects=(Resolve("youtube:abcdefghijk", lane="deck.load"),),
        events=(DownloadAsked(VIDEO, "X"), DeckChanged(moved=True)),
        result=Queued("q3", 1, playing=True),
    )
    ended = State().put(queue).put(PlaybackState(ZERO, "ended"))
    after = State().put(replace(left, history=(ZERO,))).put(loading)
    assert run(ended, video).state == after.put(followed)
    late = run(WindowState(closing=True), video)
    assert (late.effects, late.result) == ((), Queued("q0", 1, playing=False))
