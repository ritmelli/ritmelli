from dataclasses import replace

from ritmelli.audio.effects import DropTransition, ResumeDeck
from ritmelli.features.autoplay.state import AutoplayState, TempoAsked, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState, StreamAsked
from ritmelli.features.request.on_tracks_found import Requested, tracks_found
from ritmelli.features.transition.ops.no_burst_test import ARMED, PLAN, finish, told
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Hit, SearchTracks, TracksFound
from ritmelli.storage.effects import FindAudio

ADDED = "2026-01-01T00:00:00+00:00"
TEMPO = Tempo(127.46, None)
R1 = Record("r1", "One", 180.0, "dQw4w9WgXcQ", "mock:cover", "Channel", ADDED)
R2 = Record("r2", "Two", 200.0, "abcdefghijk", None, None, ADDED)
SHELF = State().put(LibraryState(shelf=(replace(R1, tempo=TEMPO), R2)))
ONE = Hit("youtube:dQw4w9WgXcQ", "One (video)", 181.0, None, None)
TWO = Hit("youtube:abcdefghijk", "Two (video)", 201.0, None, None)
NEW = Hit("youtube:zyxwvutsrqp", "New", 90.0, "Channel", "mock:thumb")
NEW_TRACK = Track(NEW.ref, "New", 90.0, "Channel", "mock:thumb", video="zyxwvutsrqp")
MEASURED = AutoplayState(analyzed=(VideoTempo(NEW.ref, TEMPO),))
SHELF_ONE = Track(
    "shelf:r1", "One", 180.0, "Channel", "mock:cover", TEMPO, R1.youtube_id
)
ZERO = Track("mock:zero", "Zero")
Q1 = Entry("q1", "mock:one", "One")
SIMILAR = Entry("q2", "mock:two", "Two", similar=True)
QUEUED = Entry(
    "q5", NEW.ref, "New", 90.0, "Channel", "mock:thumb", video=NEW_TRACK.video
)
HEARD = Hit("youtube:heard123456", "Heard", 100.0, None, None)
LIVE = Hit("youtube:livelive123", "Tide (Ao Vivo)", 100.0, None, None)
LIVE_REMIX = Hit("youtube:liveremix12", "Tide (Ao Vivo) [Remix]", 100.0, None, None)
REMIX = Hit("youtube:remix123456", "Tide (Remix)", 100.0, None, None)
SPED = Hit("youtube:spedup12345", "Tide (Speed Up)", 100.0, None, None)
EIGHT_D = Hit("youtube:eightd12345", "Tide 8D", 100.0, None, None)
ACOUSTIC = Hit("youtube:acoustic123", "Tide (Acústico)", 100.0, None, None)
ALIVE = Hit("youtube:alivecovers", "Tide Alive Covers", 100.0, None, None)


def found(start: State, hits: tuple[Hit, ...], mode: str) -> Outcome[Requested]:
    searched = SearchTracks("text", 3, 0, tag=mode)
    return tracks_found(start, TracksFound(searched, hits))


def asked(start: State, track: Track, title: str) -> Outcome[Requested]:
    played = Requested("playing_now", title, None)
    return Outcome(start, events=(DeckAsked(track, 0.0, False),), result=played)


def exact(text: str, hits: tuple[Hit, ...]) -> Outcome[Requested]:
    searched = SearchTracks(text, 5, 0, tag="now exact")
    return tracks_found(State(), TracksFound(searched, hits))


def plays(hit: Hit) -> Outcome[Requested]:
    video = hit.ref.removeprefix("youtube:")
    track = Track(hit.ref, hit.title, hit.duration, hit.channel, hit.thumb, None, video)
    return asked(State(), track, hit.title)


def test_no_hit_is_not_found_and_a_new_hit_plays_now_or_goes_before_similar() -> None:
    queue = QueueState(items=(Q1, SIMILAR), next_qid=5)
    start = State().put(queue).put(PlaybackState(ZERO, "playing")).put(MEASURED)
    none = Requested("not_found", None, None)
    assert found(start, (), "now") == Outcome(start, result=none)
    measured = replace(NEW_TRACK, tempo=TEMPO)
    assert found(start, (NEW,), "now") == asked(start, measured, "New")
    entry = replace(QUEUED, tempo=TEMPO)
    left = QueueState(items=(Q1, entry, SIMILAR), next_qid=6)
    queued = Requested("queued", "New", 2)
    added = (TempoAsked(),)
    assert found(start, (NEW,), "queue") == Outcome(start.put(left), (), added, queued)
    over_a_day, refused = replace(NEW, duration=90000.0), Rejected("request.too_long")
    assert found(start, (over_a_day,), "queue") == Outcome(start, rejected=refused)


def test_the_video_on_the_deck_stays_and_goes_on_but_once_ended_plays_again() -> None:
    playing = SHELF.put(PlaybackState(SHELF_ONE, "playing"))
    video = Track(ONE.ref, "One")
    loading = SHELF.put(PlaybackState(video, "loading", starting=True))
    paused = SHELF.put(PlaybackState(SHELF_ONE, "paused"))
    ended = SHELF.put(PlaybackState(SHELF_ONE, "ended"))
    already = Requested("already_playing", "One", None)
    assert found(playing, (ONE,), "now") == Outcome(playing, result=already)
    assert found(loading, (ONE,), "now") == Outcome(loading, result=already)
    resumed = Outcome(playing, effects=(ResumeDeck(),), result=already)
    assert found(paused, (ONE,), "queue") == resumed
    held = SHELF.put(PlaybackState(video, "paused", starting=True))
    assert found(held, (ONE,), "now").events == (StreamAsked(),)
    assert found(ended, (ONE,), "queue") == asked(ended, SHELF_ONE, "One")


def test_a_queued_video_is_never_added_twice_and_a_paused_deck_takes_it_now() -> None:
    two = Entry("q2", TWO.ref, "Two", 200.0)
    queue = QueueState((Q1, two), shuffle=True, built_order=("q2", "q1"))
    playing = SHELF.put(queue).put(PlaybackState(ZERO, "playing"))
    record = replace(queue, items=(Q1, replace(two, ref="shelf:r2")))
    paused = SHELF.put(record).put(PlaybackState(ZERO, "paused"))
    already = Requested("already_queued", "Two", 2)
    assert found(playing, (TWO,), "queue") == Outcome(playing, result=already)
    left = paused.put(replace(queue, items=(Q1,), built_order=("q1",)))
    taken = Track("shelf:r2", "Two", 200.0, video="abcdefghijk")
    assert found(paused, (TWO,), "queue") == asked(left, taken, "Two")
    video = replace(two, similar=True)
    start = SHELF.put(QueueState((Q1, video))).put(PlaybackState(SHELF_ONE, "playing"))
    pending = TransitionState(stage="finding", qid=two.qid, burst="changed")
    same = start.put(LibraryState()).put(pending)
    assert found(same, (TWO,), "queue").state[TransitionState] == pending
    armed = replace(ARMED, armed=Armed(video, PLAN), burst="asked")
    file = FindAudio("r2", lane="transition.next")
    for mix in (pending, replace(pending, burst=None), armed):
        chosen = found(start.put(mix), (TWO,), "queue")
        assert chosen.events == (TempoAsked(),)
        back = chosen.state.put(QueueState(chosen.state[QueueState].items[::-1]))
        dropped = (DropTransition(),) if mix is armed else ()
        renewed = told(back, *dropped) if mix.burst else told(back, file)
        assert finish(renewed).effects == ((file,) if mix.burst else ())


def test_an_idle_deck_plays_a_new_hit_now_even_for_the_queue() -> None:
    assert found(State(), (NEW,), "queue") == asked(State(), NEW_TRACK, "New")


def test_another_skips_the_deck_the_queue_the_played_and_the_song_on_deck() -> None:
    deck = replace(SHELF_ONE, title="Band - Tide 2 (Official Video)")
    queue = QueueState((Entry("q2", "shelf:r2", "Two"),), played=(HEARD.ref,))
    start = SHELF.put(queue).put(PlaybackState(deck, "playing"))
    taken = (ONE, TWO, HEARD, LIVE)
    assert found(start, (*taken, NEW), "now another") == asked(start, NEW_TRACK, "New")
    none = Requested("no_other_found", None, None)
    assert found(start, taken, "queue another") == Outcome(start, result=none)
    assert found(State(), (NEW,), "queue another") == asked(State(), NEW_TRACK, "New")


def test_exact_title_passes_over_a_version_unless_the_text_names_it() -> None:
    versions = (LIVE, SPED, EIGHT_D, ACOUSTIC)
    assert exact("tide", (*versions, ALIVE, NEW)) == plays(ALIVE)
    assert exact("tide", versions) == plays(LIVE)
    assert exact("Tide remixed ao vivo", (REMIX, LIVE_REMIX)) == plays(LIVE_REMIX)
    assert exact("Ao vivo Tide", (REMIX, LIVE)) == plays(LIVE)
    assert found(State(), (LIVE, NEW), "now") == plays(LIVE)
