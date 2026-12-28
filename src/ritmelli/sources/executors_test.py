import threading
from pathlib import Path

import pytest

from ritmelli import features
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.save import Save
from ritmelli.features.library.save_test import ONE, START
from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Emit, Event, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import effects
from ritmelli.sources import run as sources
from ritmelli.sources.run_find_test import plant_once
from ritmelli.storage.effects import DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run as shelf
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


class ObservedKeeper(Keeper):
    def storage_workers(self) -> int:
        return self._lines.count(self._rails["storage"])


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_saving_again_queues_the_download_after_the_deletion(mode: str) -> None:
    deleted = run(START, Delete(ONE.id))
    saved = run(deleted.state, Save(youtube_id=ONE.youtube_id))
    found = executors(mode, ("ritmelli.sources", "ritmelli.storage"))
    queued = (*deleted.effects, *saved.effects)
    storage = [type(e) for e in queued if found[type(e)].rail == "storage"]
    assert storage == [SaveShelf, DeleteAudio, SaveShelf, effects.DownloadAudio]
    keeper = ObservedKeeper(discover(features), found, START)
    assert keeper.storage_workers() == 1


def test_shutdown_keeps_a_queued_download_for_restart_without_launching_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    launched = plant_once(monkeypatch)
    monkeypatch.setattr(shelf, "memory", [])
    state, _ = shelf.opened(tmp_path, State())
    sources.download_into(tmp_path / shelf.LIBRARY)
    first, second = "aaaaaaaaaaa", "bbbbbbbbbbb"
    waiting, release = threading.Event(), threading.Event()

    def slow(effect: SaveShelf, emit: Emit) -> None:
        if effect.asked[0].ref == f"youtube:{second}":
            waiting.set()
            release.wait()
        shelf.save_shelf(effect, emit)

    found = executors("mock", ("ritmelli.audio", "ritmelli.ports"))
    found.update(executors("run", ("ritmelli.storage", "ritmelli.sources")))
    found[SaveShelf] = found[SaveShelf]._replace(run=slow)
    keeper = Keeper(discover(features), found, state)
    keeper.start()
    try:
        for video in (first, second):
            saved = keeper.submit("save", {"youtube_id": video}, Role.PC, "")
            assert saved.result().error is None
        assert waiting.wait(1.0)
        assert keeper.submit("shutdown", {}, Role.PC, "").result().error is None
    finally:
        release.set()
        keeper.stop()
    assert [request["target"] for _, request, *_ in launched] == [first]
    shelf.opened(tmp_path, State())
    assert shelf.left() == tuple(
        DownloadAsked(f"youtube:{video}", video) for video in (first, second)
    )


def test_each_event_of_the_sources_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.sources.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
