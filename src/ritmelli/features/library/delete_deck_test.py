from dataclasses import replace

from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Hit, Similar
from ritmelli.testing import run

ADDED = "2000-01-01T00:00:00"
FILE = Record("r1", "File", 200.0, None, None, None, ADDED)
GONE = Record("r2", "Gone", 200.0, "gone0000001", None, None, ADDED)
VIDEO = "youtube:gone0000001"
NEXT = Track("youtube:next0000001", "Next")
OLD = tuple(f"youtube:{n:011d}" for n in range(2000))


def _deck(ref: str, played: tuple[str, ...] = (), /) -> State:
    shelf = State().put(LibraryState(shelf=(FILE, GONE)))
    deck = PlaybackState(Track(ref, "Deck"), "playing")
    return shelf.put(deck).put(QueueState(played=played))


def test_a_record_deleted_while_it_streams_stays_out_of_history_and_radio() -> None:
    retired, _ = retire(run(_deck(VIDEO), Delete("r2")).state)
    assert retired[QueueState].history == ()
    on_next = retired.put(PlaybackState(NEXT, "playing"))
    assert left_out(on_next) == {VIDEO, NEXT.ref}


def test_only_a_record_with_a_video_on_the_deck_joins_the_videos_played() -> None:
    off_deck = run(_deck("shelf:r1", OLD), Delete("r2")).state
    no_video = run(_deck("shelf:r1", OLD), Delete("r1")).state
    on_deck = run(_deck("shelf:r2", OLD), Delete("r2")).state
    again = run(_deck("shelf:r2", (VIDEO,)), Delete("r2")).state
    assert off_deck[QueueState].played == no_video[QueueState].played == OLD
    assert on_deck[QueueState].played == (*OLD[1:], VIDEO)
    assert again[QueueState].played == (VIDEO,)


def test_the_similar_tracks_climb_from_the_deck_once_its_record_is_deleted() -> None:
    tempo = Tempo(100.0, 100.0)
    bpm = {"far": 140.0, "near": 102.0}
    hits = {name: Hit(f"youtube:{name:0<11}", name, 200.0, None, None) for name in bpm}
    tempos = (VideoTempo(hits[name].ref, Tempo(b, b)) for name, b in bpm.items())
    deck = PlaybackState(Track("shelf:r2", "Gone", tempo=tempo), "playing")
    shelf = LibraryState(shelf=(replace(GONE, tempo=tempo),))
    start = State().put(shelf).put(deck).put(AutoplayState(analyzed=tuple(tempos)))
    left = run(start, Delete("r2")).state
    radio = tuple(Similar(hit, "song") for hit in hits.values())
    found = order_by_tempo(left.put(replace(left[AutoplayState], found=radio))).state
    assert [each.title for each in found[QueueState].items] == ["near", "far"]
