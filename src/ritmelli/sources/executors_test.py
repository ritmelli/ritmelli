import json
import threading
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli import features
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.save import Save
from ritmelli.features.library.save_test import ONE, START
from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import children, effects
from ritmelli.sources import run as sources
from ritmelli.sources.run_download_test import Recording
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


class ObservedKeeper(Recording):
    def storage_workers(self) -> int:
        return self._lines.count(self._rails["storage"])

    def wait_for_inbox(self) -> None:
        self._threads[0].join()


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_saving_again_queues_the_download_after_the_deletion(mode: str) -> None:
    found = executors(mode, ("ritmelli.sources",))
    assert {effect: each.rail for effect, each in found.items()} == RAIL_OF
    found.update(executors(mode, ("ritmelli.storage",)))
    deleted = run(START, Delete(ONE.id))
    saved = run(deleted.state, Save(youtube_id=ONE.youtube_id))
    queued = (*deleted.effects, *saved.effects)
    storage = [type(e) for e in queued if found[type(e)].rail == "storage"]
    assert storage == [SaveShelf, DeleteAudio, SaveShelf, effects.DownloadAudio]
    assert ObservedKeeper(discover(features), found, START).storage_workers() == 1


class ObservedOpening:
    def __init__(self) -> None:
        self.lock = children.opening
        self.waiting = threading.Event()

    def __enter__(self) -> None:
        if not self.lock.acquire(blocking=False):
            self.waiting.set()
            self.lock.acquire()

    def __exit__(self, *_: object) -> None:
        self.lock.release()


def save(keeper: Keeper, video: str) -> None:
    saved = keeper.submit("save", {"youtube_id": video}, Role.PC, "")
    assert saved.result().error is None


@pytest.fixture
def keeper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ObservedKeeper:
    monkeypatch.setattr(shelf, "memory", [])
    monkeypatch.setattr(sources, "downloads", tmp_path / shelf.LIBRARY)
    state, _ = shelf.opened(tmp_path, State())
    found = executors("mock", ("ritmelli.audio", "ritmelli.ports"))
    found.update(executors("run", ("ritmelli.storage", "ritmelli.sources")))
    return ObservedKeeper(discover(features), found, state)


def test_shutdown_keeps_queued_downloads_for_restart_without_launching_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, keeper: ObservedKeeper
) -> None:
    opening = ObservedOpening()
    monkeypatch.setattr(children, "opening", opening)
    videos = ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
    started, busy = threading.Event(), threading.Event()
    sent: list[str] = []

    def send(line: str) -> None:
        sent.append(json.loads(line)["target"])
        started.set()

    def opened(*_: object) -> Mock:
        if threading.current_thread() is lookup:
            busy.set()
            keeper.wait_for_inbox()
        return Mock(send=send)

    launch = Mock(side_effect=opened)
    monkeypatch.setattr(children, "open_child", launch)
    similar = effects.FindSimilar("youtube:ddddddddddd", 50, 60.0, 600.0)
    lookup = threading.Thread(target=sources.find_similar, args=(similar, keeper.post))
    keeper.start()
    try:
        save(keeper, videos[0])
        assert started.wait(2)
        lookup.start()
        assert busy.wait(2)
        save(keeper, videos[1])
        assert opening.waiting.wait(2)
        save(keeper, videos[2])
        assert keeper.submit("shutdown", {}, Role.PC, "").result().error is None
        _, first_answer, _, _ = launch.call_args_list[0].args
        first_answer('{"progress": 0.5}')
    finally:
        keeper.stop()
        if lookup.is_alive():
            lookup.join()
    assert launch.call_count == 2
    assert sent == [videos[0], "ddddddddddd"]
    assert any(isinstance(e, effects.DownloadProgressed) for e in keeper.posted)
    assert not any(isinstance(e, effects.DownloadFailed) for e in keeper.posted)
    shelf.opened(tmp_path, State())
    assert shelf.left() == tuple(DownloadAsked(f"youtube:{v}", v) for v in videos)


def test_shutdown_while_the_download_child_opens_closes_it_without_a_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, keeper: ObservedKeeper
) -> None:
    opening = threading.Event()
    child = Mock()
    video = "aaaaaaaaaaa"

    def opened(
        _argv: object, heard: Callable[[str | None], None], *_rest: object
    ) -> Mock:
        child.close.side_effect = lambda: heard(None)
        opening.set()
        keeper.wait_for_inbox()
        return child

    monkeypatch.setattr(children, "open_child", opened)
    keeper.start()
    try:
        save(keeper, video)
        assert opening.wait(2)
        assert keeper.submit("shutdown", {}, Role.PC, "").result().error is None
    finally:
        keeper.stop()
    child.send.assert_not_called()
    child.close.assert_called_once_with()
    assert not any(isinstance(e, effects.DownloadFailed) for e in keeper.posted)
    shelf.opened(tmp_path, State())
    assert shelf.left() == (DownloadAsked(f"youtube:{video}", video),)


def test_each_event_of_the_sources_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.sources.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
