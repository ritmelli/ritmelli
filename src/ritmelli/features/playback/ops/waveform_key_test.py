from ritmelli.audio.effects import LoadDeck
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.ops.waveform_key import waveform_key
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolve, Resolved

LINK = "youtube:https://www.youtube.com/live/abcdefghijk?si=x"
OTHER = "youtube:https://www.youtube.com/live/other000001?si=y"


def test_a_downloaded_recommendation_keeps_the_waveform_under_the_visor_key() -> None:
    ref = "youtube:abcdefghijk"
    track = Track(ref, "Two", similar=True)
    state = State().put(PlaybackState(track, "loading"))
    found = Resolved(Resolve(ref, similar=True), "next.webm", "abcdefghijk")
    played = play_stream(state, found)
    load = played.reply_on
    assert isinstance(load, LoadDeck)
    assert load.keep_waveform and load.tag == waveform_key(played.state, ref)
    chosen = Resolved(Resolve(ref, stream_error="403"), "next.webm", "abcdefghijk")
    deck = PlaybackState(Track(ref, "Two"), "loading", backup=(chosen.of,))
    assert play_stream(State().put(deck), chosen).reply_on == load


def test_the_deck_track_gives_its_youtube_video_id_for_a_link() -> None:
    on_air = Track(LINK, "Live", video="abcdefghijk")
    other = Track(OTHER, "Other", video="other000001")
    assert waveform_key(State().put(PlaybackState(on_air)), LINK) == (
        "youtube:abcdefghijk"
    )
    assert waveform_key(State().put(PlaybackState(other)), LINK) == LINK


def test_the_newest_matching_history_track_gives_its_youtube_video_id() -> None:
    older = Track(LINK, "Old", video="old00000001")
    newer = Track(LINK, "New", video="new00000002")
    state = State().put(QueueState(history=(older, newer)))
    assert waveform_key(state, LINK) == "youtube:new00000002"


def test_an_unresolved_video_falls_through_to_a_resolved_one() -> None:
    unresolved = Track(LINK, "Live", video="https://www.youtube.com/live/x")
    resolved = Entry("q1", LINK, "Live", video="abcdefghijk")
    state = State().put(PlaybackState(unresolved)).put(QueueState(items=(resolved,)))
    assert waveform_key(state, LINK) == "youtube:abcdefghijk"
