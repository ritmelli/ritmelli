import os
import queue
import re
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

import ritmelli.features
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import ALBUM_LOOKUPS_AT_ONCE
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.sources import children, run
from ritmelli.sources.effects import (
    AlbumTrackSkipped,
    ChannelFound,
    DownloadAudio,
    Downloaded,
    DownloadFailed,
    DownloadProgressed,
    FindAlbumTrack,
    FindChannel,
    Similar,
)
from ritmelli.sources.run_find_test import (
    HIT,
    SENT,
    plant_child_that_cannot_start,
    plant_once,
)
from ritmelli.sources.run_test import NOT_STARTED, plant_source


class Recording(Keeper):
    def __init__(self, *given: Any) -> None:
        super().__init__(*given)
        self.posted: list[Event] = []
        self.subscribers = 0

    def post(self, event: Event, /) -> None:
        self.posted.append(event)
        super().post(event)

    def subscribe(self, watcher: Callable[[Snapshot], None], /) -> Callable[[], None]:
        self.subscribers += 1
        return super().subscribe(watcher)

    def skipped(self) -> list[str]:
        return [e.of.hit.ref for e in self.posted if isinstance(e, AlbumTrackSkipped)]


def test_a_download_sends_progress_then_its_file_and_when_it_came(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    onced = plant_once(monkeypatch)
    deleted, other = tmp_path / "abcdefghijk.webm", tmp_path / "other.webm"
    for path in (deleted, other):
        path.touch()
        os.utime(path, (1, 1))
    run.download_into(tmp_path)
    effect = DownloadAudio("j1", "planted:abcdefghijk")
    events: list[Event] = []
    run.download_audio(effect, events.append)
    assert (events, other.stat().st_mtime, deleted.stat().st_mtime > 1) == ([], 1, True)
    [(name, request, timeout, progress, done)] = onced
    sent = {"op": "download", "target": "abcdefghijk", "folder": str(tmp_path)}
    assert (name, request, timeout) == ("planted", sent, None)
    progress(0.5)
    before = f"{datetime.now(UTC).astimezone():%Y-%m-%dT%H:%M:%S}"
    done({"file": "abcdefghijk.webm", "hit": SENT})
    added = vars(events[-1])["added"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", added)
    after = f"{datetime.now(UTC).astimezone():%Y-%m-%dT%H:%M:%S}"
    assert before <= added <= after
    assert events == [
        DownloadProgressed("j1", 0.5),
        Downloaded(effect, "abcdefghijk.webm", HIT, added),
    ]
    refused = Mock(side_effect=PermissionError)
    monkeypatch.setattr(os, "utime", refused)
    run.download_audio(DownloadAudio("j2", "planted:https://e.com/a"), events.append)
    assert {call.args for call in refused.mock_calls} == {(deleted,), (other,)}


def test_a_download_with_no_folder_fails_without_a_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    onced = plant_once(monkeypatch)
    effect = DownloadAudio("j1", "planted:abcdefghijk")
    events: list[Event] = []
    run.download_audio(effect, events.append)
    assert events == [DownloadFailed(effect, "no download folder")]
    assert onced == []


def test_a_download_whose_child_cannot_start_fails_with_its_reason(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plant_child_that_cannot_start(monkeypatch)
    monkeypatch.setattr(run, "downloads", tmp_path / "library")
    effect = DownloadAudio("j1", "planted:abcdefghijk")
    events: list[Event] = []
    run.download_audio(effect, events.append)
    assert events == [DownloadFailed(effect, NOT_STARTED)]


def test_a_download_whose_child_quits_before_the_request_fails_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plant_source(monkeypatch)
    monkeypatch.setattr(run, "downloads", tmp_path)
    ends: list[Callable[[str | None], None]] = []
    closed: list[int] = []

    def broken(_line: str) -> None:
        raise OSError(22, "Invalid argument")

    def opened(
        _argv: object, heard: Callable[[str | None], None], *_rest: object
    ) -> SimpleNamespace:
        ends.append(heard)
        if len(ends) == 1:
            heard(None)
        return SimpleNamespace(send=broken, close=lambda: closed.append(len(ends)))

    monkeypatch.setattr(children, "open_child", opened)
    gone, broke = (DownloadAudio(job, "planted:abcdefghijk") for job in ("j1", "j2"))
    events: list[Event] = []
    run.download_audio(gone, events.append)
    run.download_audio(broke, events.append)
    ends[-1](None)
    assert events == [
        DownloadFailed(gone, "the planted source quit without an answer"),
        DownloadFailed(broke, "[Errno 22] Invalid argument"),
    ]
    assert closed == [1, 2]


def test_autoplay_lookups_skip_when_invalidated_and_order_launch_with_off(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    n, opened = int(ALBUM_LOOKUPS_AT_ONCE), list[str]()
    hits = [replace(HIT, ref=f"planted:{i:011d}", title=f"T{i}") for i in range(n + 1)]
    both = threading.Barrier(3, timeout=1.0)
    go, freed, paused, four, in_once, let = (threading.Event() for _ in range(6))
    hold: dict[str, Any] = {h.ref: lambda: (both.wait(), go.wait(1.0)) for h in hits}

    def split(ref: str) -> tuple[str, str]:
        hold.get(ref, lambda: None)()
        return ("planted", ref.partition(":")[2])

    def once(_n: str, req: dict[str, Any], *_rest: Any) -> None:
        opened.append(ref := req["hit"]["ref"])
        four.set() if len(opened) == n else None
        (in_once.set(), let.wait(1.0)) if ref == hits[-1].ref else None

    monkeypatch.setattr(children, "split", split)
    monkeypatch.setattr(children, "once", once)
    s, find = AutoplayState, Executor(FindAlbumTrack, "sources", run.find_album_track)
    ex = {**executors("mock", EFFECT_PACKAGES), FindAlbumTrack: find}
    state = State().put(s(False, found=tuple(Similar(h, "video") for h in hits)))
    keeper = Recording(discover(ritmelli.features), ex, state)
    keeper.subscribe(lambda n: freed.set() if not n.state[s].looking_up else None)
    request.addfinalizer(keeper.stop)
    keeper.start()
    assert (
        not keeper.submit("autoplay", {"on": True}, Role.PHONE, "on1").result().error
        and both.wait() >= 0
    )
    keeper.submit("autoplay", {"on": False}, Role.PHONE, "off1").result()
    hold.clear()
    go.set()
    assert (
        freed.wait(1.0)
        and opened == []
        and sorted(keeper.skipped()) == [h.ref for h in hits[:n]]
    )
    run.find_album_track(FindAlbumTrack(HIT, None, tag="cover"), keeper.post)
    go.clear()
    hold[hits[0].ref] = lambda: (paused.set(), go.wait(1.0))
    keeper.submit("autoplay", {"on": True}, Role.PHONE, "on2").result()
    assert opened[0] == HIT.ref and paused.wait(1.0) and four.wait(1.0)
    q0 = keeper.snapshot().state[QueueState].items[0].qid
    assert not keeper.submit("remove", {"qid": q0}, Role.PHONE, "rm").result().error
    go.set()
    assert (
        in_once.wait(1.0)
        and set(keeper.snapshot().state[s].looking_up) == {h.ref for h in hits[1:]}
        and keeper.skipped()[n:] == [hits[0].ref]
    )
    off = keeper.submit("autoplay", {"on": False}, Role.PHONE, "off2")
    with pytest.raises(TimeoutError):
        off.result(0.05)
    let.set()
    assert off.result(1.0).error is None and keeper.subscribers == 2
    assert (len(opened), set(opened)) == (n + 1, {HIT.ref, *(h.ref for h in hits[1:])})


def test_two_channels_are_asked_of_reserves_side_by_side_and_a_failure_is_logged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_source(monkeypatch)
    videos = ("abcdefghijk", "bcdefghijkl")
    failed, found = (FindChannel(f"planted:{video}") for video in videos)
    both, asked = threading.Barrier(3, timeout=1.0), dict[str, tuple[Any, ...]]()

    def reserve(*request: Any) -> str:
        asked[request[1]["target"]] = (*request, threading.current_thread().daemon)
        both.wait()
        if request[1]["target"] == videos[0]:
            raise ChildProcessError("the planted source quit")
        return "Tide Band"

    monkeypatch.setattr(children, "ask_reserve", reserve)
    told, events = queue.SimpleQueue[str](), queue.SimpleQueue[Event]()
    monkeypatch.setattr(sys, "stderr", SimpleNamespace(write=told.put))
    run.find_channel(failed, events.put)
    run.find_channel(found, events.put)
    both.wait()
    assert events.get(timeout=1.0) == ChannelFound(found, "Tide Band")
    assert told.get(timeout=1.0) == (
        "channel: couldn't look up planted:abcdefghijk: the planted source quit"
    )
    timeout = run.CHANNEL_TIMEOUT
    sent = {
        v: ("planted", {"op": "channel", "target": v}, timeout, True) for v in videos
    }
    assert asked == sent
