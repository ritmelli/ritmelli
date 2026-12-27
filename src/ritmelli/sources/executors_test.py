import pytest

from ritmelli.kernel import Event
from ritmelli.kernel.effect import executors
from ritmelli.sources import effects
from ritmelli.storage.effects import DeleteAudio

RAIL_OF = {
    effects.PrepareAudio: "sources",
    effects.Resolve: "sources",
    effects.FindChannel: "sources",
    effects.SearchTracks: "sources",
    effects.FindSongs: "sources",
    effects.FindSimilar: "sources",
    effects.FindAlbumTrack: "sources",
    effects.DownloadAudio: "storage",
    effects.WarmSources: "sources",
}
FEATURE_OF = {
    effects.Resolved: None,
    effects.ResolveFailed: None,
    effects.ChannelFound: None,
    effects.TracksFound: None,
    effects.SearchFailed: None,
    effects.SongsFound: None,
    effects.SongsFailed: None,
    effects.SimilarFound: None,
    effects.SimilarFailed: None,
    effects.AlbumTrackFound: None,
    effects.AlbumTrackFailed: None,
    effects.AlbumTrackSkipped: None,
    effects.DownloadProgressed: "library",
    effects.Downloaded: None,
    effects.DownloadFailed: None,
}


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_each_mode_runs_each_effect_of_the_sources_on_its_rail(mode: str) -> None:
    found = executors(mode, ("ritmelli.sources",))
    assert {effect: each.rail for effect, each in found.items()} == RAIL_OF


def test_a_download_waits_for_the_delete_of_a_file_that_it_may_find() -> None:
    found = executors("run", ("ritmelli.sources", "ritmelli.storage"))
    assert found[effects.DownloadAudio].rail == found[DeleteAudio].rail


def test_each_event_of_the_sources_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.sources.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
