import json
import random
from pathlib import Path

import pytest

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Effect, Emit, Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadFailed, Hit
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run
from ritmelli.transports.run_test import cold, no_pedal

LINK = "https://downloads.example.com/a-long-folder-name/A-Song-With-A-Long-Name.mp3"
IDS = {each: each for each in ("bbbbbbbbbbb", "aBcDeFgHiJk", "AbCdEfGhIjK")}
SONGS = {**IDS, LINK: "A-Song~0f0f0f0f"}
ACTIONS = ("save", "play_now", "enqueue", "delete", "shelf", "fail", "close")


class Runs:
    """The app opened again and again on one data folder. left has the label and the
    starts of each song still to come."""

    def __init__(self, folder: Path, live: list[DownloadAudio], /) -> None:
        self.folder, self.live = folder, live
        self.left: dict[str, tuple[str, int]] = {}
        self.running: list[str] = []
        self.shelf: list[str] = []
        self.keeper = self.opened()

    def opened(self) -> Keeper:
        self.live.clear()
        left = self.left.items()
        self.left = {song: (name, n + 1) for song, (name, n) in left if n < 3}
        self.running = list(self.left)
        keeper, _ = run.keeper_of(REGISTRY, self.folder)
        keeper.start()
        return keeper

    def ask(self, command: str, song: str, /) -> None:
        name = f" {command} of {song} "
        args = {"url" if song == LINK else "youtube_id": song, "title": name}
        self.keeper.submit(command, args, Role.PC, "").result()
        if song in self.running:
            self.left[song] = (self.left[song][0], 0)
        elif song not in self.shelf:
            self.running.append(song)
            self.left[song] = (name, 0)

    def end(self, how: str, song: str, /) -> None:
        if song not in self.running:
            return
        of, video = self.live.pop(self.running.index(song)), SONGS[song]
        self.running.remove(song)
        hit = Hit(f"youtube:{video}", "Song", 180.0, None, None)
        came = Downloaded(of, f"{video}.webm", hit, "2000-01-01")
        self.keeper.post(came if how == "shelf" else DownloadFailed(of, how))
        if how == "shelf":
            del self.left[song]
            self.shelf += [video] if video not in self.shelf else []

    def act(self, name: str, song: str, /) -> None:
        if name == "close":
            self.keeper.stop()
            self.keeper = self.opened()
        elif name == "delete":
            self.keeper.submit(name, {"id": SONGS[song]}, Role.PC, "").result()
            self.shelf = [each for each in self.shelf if each != SONGS[song]]
        else:
            (self.end if name in ("shelf", "fail") else self.ask)(name, song)

    def check(self) -> None:
        self.keeper.submit("", {}, Role.PC, "").result()
        library = self.keeper.snapshot().state[LibraryState]
        jobs = [(e.id, e.label) for e in library.downloads if e.status == "running"]
        assert jobs == [(f"youtube:{e}", self.left[e][0]) for e in self.running]
        assert [each.ref for each in self.live] == [ref for ref, _ in jobs]
        assert [each.id for each in library.shelf] == self.shelf
        if self.left:
            file = self.folder / "library" / "shelf.json"
            rows = json.loads(file.read_bytes())["downloads"]
            left = [(f"youtube:{song}", *each) for song, each in self.left.items()]
            assert [tuple(each.values()) for each in rows] == left


def test_a_song_asked_for_goes_on_at_the_next_three_starts_until_it_is_on_the_shelf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live: list[DownloadAudio] = []

    def download(effect: DownloadAudio, _emit: Emit, /) -> None:
        live.append(effect)

    def mixed() -> dict[type[Effect], Executor]:
        storage = executors("run", ("ritmelli.storage",)).items()
        now = {effect: each._replace(rail="sound") for effect, each in storage}
        now[DownloadAudio] = Executor(DownloadAudio, "sound", download)
        return {**executors("mock", EFFECT_PACKAGES), **now}

    monkeypatch.setattr(children, "warm", cold)
    monkeypatch.setattr(run, "download_into", cold)
    monkeypatch.setattr(run, "pedal_of", no_pedal)
    monkeypatch.setattr(run, "mixed_executors", mixed)
    draw = random.Random(1)
    for evening in range(6):
        runs = Runs(tmp_path / str(evening), live)
        first = [*(("save", song) for song in SONGS), ("close", LINK)]
        drawn = [(draw.choice(ACTIONS), draw.choice([*SONGS])) for _ in range(40)]
        for name, song in first + drawn:
            runs.act(name, song)
            runs.check()
        runs.keeper.stop()
