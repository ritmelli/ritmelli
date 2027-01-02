from dataclasses import FrozenInstanceError, fields

import pytest

from ritmelli.kernel import Event
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFailed,
    AlbumTrackFound,
    DownloadAudio,
    Downloaded,
    DownloadFailed,
    DownloadProgressed,
    DownloadSkipped,
    FindAlbumTrack,
    FindSimilar,
    FindSongs,
    Hit,
    Resolve,
    Resolved,
    ResolveFailed,
    SearchFailed,
    SearchTracks,
    Similar,
    SimilarFailed,
    SimilarFound,
    SongsFailed,
    SongsFound,
    TracksFound,
    WarmSources,
)
from ritmelli.sources.mock import (
    download_audio,
    find_album_track,
    find_similar,
    find_songs,
    resolve,
    search_tracks,
    warm_sources,
)


def test_the_mock_resolves_a_track_to_memory_and_refuses_mock_refuse() -> None:
    one, refuse = Resolve("mock:one"), Resolve("mock:refuse")
    events: list[Event] = []
    resolve(one, events.append)
    resolve(refuse, events.append)
    assert events == [
        Resolved(one, "memory:mock:one"),
        ResolveFailed(refuse, "mock refused"),
    ]


def hit(ref: str, title: str) -> Hit:
    return Hit(ref, title, 180.0, "Mock", None)


def test_the_mock_search_finds_titles_or_the_video_of_a_link_or_fails() -> None:
    o, e = SearchTracks("o", 2, 0, tag="queue"), SearchTracks("E", 20, 1)
    our, fail = SearchTracks("our", 5, 0), SearchTracks("mock:fail", 8, 0)
    late, gone = SearchTracks("mock:late", 8, 0), SearchTracks("mock:quit", 8, 0)
    link = SearchTracks("https://youtu.be/abcdefghijk", 1, 0)
    events: list[Event] = []
    for effect in (o, e, our, link, fail, late, gone):
        search_tracks(effect, events.append)
    assert events == [
        TracksFound(o, (hit("mock:one", "One"), hit("mock:two", "Two"))),
        TracksFound(e, (hit("mock:three", "Three"), hit("mock:five", "Five"))),
        TracksFound(our, (hit("mock:four", "Four"),)),
        TracksFound(link, (hit("mock:abcdefghijk", "Abcdefghijk"),)),
        SearchFailed(fail, "mock failed"),
        SearchFailed(late, "mock timed out", case="late"),
        SearchFailed(gone, "mock quit", case="quit"),
    ]


def test_a_hit_a_similar_and_an_album_track_are_frozen() -> None:
    one = hit("mock:one", "One")
    for each in (
        one,
        Similar(one, "song"),
        AlbumTrack("mock:one", "One", "Mock", None, 1.0),
    ):
        with pytest.raises(FrozenInstanceError):
            delattr(each, fields(each)[0].name)


def test_the_mock_downloads_a_mock_track_after_half_and_refuses_the_rest() -> None:
    one, refuse = DownloadAudio("j1", "mock:one"), DownloadAudio("j1", "mock:refuse")
    video = DownloadAudio("j2", "youtube:abcdefghijk")
    live, kept = (DownloadAudio("j3", "mock:live-stream", e) for e in (False, True))
    events: list[Event] = []
    for effect in (one, refuse, video, live, kept):
        download_audio(effect, events.append)
    assert events == [
        DownloadProgressed("j1", 0.5),
        Downloaded(one, "one.mock", hit("mock:one", "One"), "2000-01-01T00:00:00"),
        DownloadFailed(refuse, "mock refused"),
        DownloadFailed(video, "mock downloads only mock refs"),
        DownloadSkipped(live),
    ]


def test_the_mock_finds_the_others_in_the_window_and_the_album_track() -> None:
    one, video = hit("mock:one", "One"), hit("youtube:abcdefghijk", "Paper Moons")
    window = FindSimilar("mock:one", 2, 180.0, 180.0)
    longer = FindSimilar("mock:one", 2, 200.0, 600.0)
    shorter = FindSimilar("mock:one", 2, 60.0, 100.0)
    refused = FindSimilar("mock:refuse", 2, 60.0, 600.0)
    album, video_album = FindAlbumTrack(one, "video"), FindAlbumTrack(video, "upload")
    refuse = FindAlbumTrack(hit("mock:refuse", "Refused"), None)
    events: list[Event] = []
    for similar in (window, longer, shorter, refused):
        find_similar(similar, events.append)
    for asked in (album, refuse, video_album):
        find_album_track(asked, events.append)
    two, three = hit("mock:two", "Two"), hit("mock:three", "Three")
    assert events == [
        SimilarFound(window, (Similar(two, "song"), Similar(three, "song"))),
        SimilarFound(longer, ()),
        SimilarFound(shorter, ()),
        SimilarFailed(refused, "mock refused"),
        AlbumTrackFound(album, AlbumTrack("mock:one", "One", "Mock", None, 180.0)),
        AlbumTrackFailed(refuse, "mock refused"),
        AlbumTrackFound(video_album, None),
    ]


def test_the_mock_finds_songs_or_one_for_a_link_and_warms_with_no_event() -> None:
    now, fail = FindSongs("o", 2, tag="now"), FindSongs("mock:fail", 3)
    link = FindSongs("remix v=abcdefghijk", 3)
    events: list[Event] = []
    for effect in (now, link, fail):
        find_songs(effect, events.append)
    warm_sources(WarmSources(), events.append)
    assert events == [
        SongsFound(now, (hit("mock:one", "One"), hit("mock:two", "Two"))),
        SongsFound(link, (hit("mock:one", "One"),)),
        SongsFailed(fail, "mock failed"),
    ]
