from dataclasses import replace
from itertools import product

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import Download, LibraryState, Record, Tempo
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Resolve, Similar
from ritmelli.storage.effects import FindAudio

ZERO = Track("mock:zero", "Zero")
Q1 = Entry("q1", "mock:one", "One")
LOADING = PlaybackState(
    Track("mock:one", "One"), "loading", anchor=Anchor(0, 0.0), starting=True
)
RESOLVE = Resolve("mock:one", lane="deck.load")


def test_the_history_keeps_the_last_50_tracks() -> None:
    fifty = tuple(Track(f"mock:{n}", str(n)) for n in range(50))
    queue = QueueState(items=(Q1,), history=fifty)
    state = State().put(queue).put(PlaybackState(ZERO, "playing"))
    left = QueueState(history=(*fifty[1:], ZERO))
    read = (ReadPosition("save:mock:zero"),)
    assert advance(state) == (State().put(left).put(LOADING), read, RESOLVE)


def test_with_no_track_on_the_deck_the_history_stays() -> None:
    state = State().put(QueueState(items=(Q1,), history=(ZERO,)))
    left = QueueState(history=(ZERO,))
    assert advance(state) == (State().put(left).put(LOADING), (), RESOLVE)


def test_the_deck_gets_what_the_entry_knows_and_the_entry_leaves_the_order() -> None:
    tempo, video = Tempo(127.46, None), "abcdefghijk"
    known = ("One", 200.0, "Channel", "mock:cover")
    q1 = Entry(
        "q1",
        "mock:one",
        *known,
        similar=True,
        tempo=tempo,
        video=video,
        seed_title="Seed",
    )
    q2 = Entry("q2", "mock:two", "Two")
    shuffled = QueueState(items=(q1, q2), shuffle=True, built_order=("q2", "q1"))
    left = QueueState(items=(q2,), shuffle=True, built_order=("q2",))
    one = Track("mock:one", *known, tempo, video, True, "Seed")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    found = Resolve("mock:one", lane="deck.load", similar=True)
    assert advance(State().put(shuffled)) == (State().put(left).put(deck), (), found)


def test_a_chosen_video_or_live_takes_the_similar_out_a_similar_or_mock_not() -> None:
    two = Entry("q2", "youtube:bbbbbbbbbbb", "Two", similar=True)
    three = Entry("q3", "mock:three", "Three", similar=True)
    video = Entry("q1", "youtube:aaaaaaaaaaa", "One")
    link = "youtube:https://www.youtube.com/live/ccccccccccc"
    live = Entry("q4", link, "Live", video="ccccccccccc")
    found = (Similar(Hit(two.ref, "Two", None, None, None), "song"),)
    base = "youtube:base0000001"
    start = State().put(AutoplayState(found=found, found_of=base, seed_title="Base"))
    queues = ((video, two), (two, Q1, three), (Q1, two), (live, two))
    taken = [advance(start.put(QueueState(items=each))) for each in queues]
    left = [each and each[0][QueueState].items for each in taken]
    autoplay = [each and each[0][AutoplayState] for each in taken]
    seen = [
        a and (len(a.found), a.found_of, a.last_similar, a.seed_title) for a in autoplay
    ]
    assert (left, seen) == (
        [(), (Q1, three), (two,), ()],
        [
            (0, video.ref, None, "One"),
            (1, base, two.ref, "Base"),
            (1, base, None, "Base"),
            (0, "youtube:ccccccccccc", None, "Live"),
        ],
    )


def test_a_song_saved_since_it_was_queued_plays_the_file_of_its_record() -> None:
    video = "youtube:aaaaaaaaaaa"
    record = Record("r1", "One", 180.0, "aaaaaaaaaaa", None, "Channel", "2026-01-01")
    queue = QueueState(items=(Entry("q1", video, "One", 180.0, job=video),))
    state = State().put(LibraryState(shelf=(record,))).put(queue)
    one = Track("shelf:r1", "One", 180.0, "Channel", video="aaaaaaaaaaa")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    after = state.put(QueueState()).put(deck)
    followed = after.put(AutoplayState(found_of=video, seed_title="One"))
    assert advance(state) == (followed, (), FindAudio("r1", lane="deck.load"))


def test_a_downloaded_live_takes_the_similar_out_as_its_record_does() -> None:
    link = "youtube:https://www.youtube.com/live/ccccccccccc"
    record = Record("r1", "Live", 180.0, "ccccccccccc", None, None, "2026-01-01")
    job = Download(link, "download", "Live", "done", 1.0, None, "r1", False, 0.0)
    two = Entry("q2", "youtube:bbbbbbbbbbb", "Two", similar=True)
    queue = QueueState(items=(Entry("q1", link, "Live", job=link), two))
    state = State().put(LibraryState(shelf=(record,), downloads=(job,))).put(queue)
    state = state.put(AutoplayState(found_of="youtube:base0000001"))
    taken = advance(state.put(PlaybackState(ZERO, "ended")))
    assert taken is not None and taken[0][QueueState].items == ()
    assert taken[0][AutoplayState].found_of == "youtube:ccccccccccc"


def test_a_chosen_record_takes_its_moved_video_out_and_leaves_another_one() -> None:
    record = Record("r1", "One", None, "aaaaaaaaaaa", None, None, "")
    shelf = State().put(LibraryState(shelf=(record,)))
    chosen = Entry("q1", "shelf:r1", "One")
    same = Entry("q2", "youtube:aaaaaaaaaaa", "One", similar=True, pinned=True)
    other = Entry("q3", "youtube:bbbbbbbbbbb", "Two", similar=True, pinned=True)
    taken = advance(shelf.put(QueueState(items=(chosen, same, other))))
    assert taken and taken[0][QueueState].items == (other,)


def test_a_chosen_clip_takes_its_video_and_album_track_out_of_the_moved() -> None:
    clip, album = "youtube:aBcD234-x_Y", "youtube:eFgH567-z_W"
    track = AlbumTrack(album, "One", None, None, None)
    known = AutoplayState(looked_up=(VideoAlbumTrack(clip, track),))
    chosen = Entry("q1", clip, "One")
    same = Entry("q2", clip, "One", similar=True, pinned=True)
    near = (replace(same, ref=clip.lower()), replace(same, ref=album.lower()))
    stay = tuple(replace(each, qid=f"q{n}") for n, each in enumerate(near, 4))
    loose = replace(near[0], qid="q6", pinned=False, video=clip.lower()[8:])
    items = (chosen, same, *stay, loose, replace(same, qid="q3", ref=album))
    for on, heard in product((True, False), repeat=2):
        played = (near[0].ref,) if heard else ()
        queue = QueueState(items=items, shuffle=heard, played=played)
        taken = advance(State().put(replace(known, on=on)).put(queue))
        assert taken and taken[0][QueueState].items == stay
