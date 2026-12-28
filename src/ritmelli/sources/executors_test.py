import pytest

from ritmelli.features.library.delete import Delete
from ritmelli.features.library.save import Save
from ritmelli.features.library.save_test import ONE, START
from ritmelli.kernel import Event
from ritmelli.kernel.effect import THREADS, executors
from ritmelli.sources import effects
from ritmelli.storage.effects import DeleteAudio, SaveShelf
from ritmelli.testing import run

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


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_saving_again_queues_the_download_after_the_deletion(mode: str) -> None:
    deleted = run(START, Delete(ONE.id))
    saved = run(deleted.state, Save(youtube_id=ONE.youtube_id))
    found = executors(mode, ("ritmelli.sources", "ritmelli.storage"))
    queued = (*deleted.effects, *saved.effects)
    storage = [type(e) for e in queued if found[type(e)].rail == "storage"]
    assert storage == [SaveShelf, DeleteAudio, SaveShelf, effects.DownloadAudio]
    assert THREADS["storage"] == 1


def test_each_event_of_the_sources_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.sources.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
