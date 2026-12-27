import random
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Effect, Emit, Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.ports.sound_device import start as sound
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadFailed, Hit
from ritmelli.storage import disk
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf.downloads_test import held, no_room
from ritmelli.storage.shelf.file import STARTS
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run
from ritmelli.transports.run_test import cold, no_pedal, quiet

LINK = "https://downloads.example.com/a-long-folder-name/A-Song-With-A-Long-Name.mp3"
ONE = "aBcDeFgHiJk"
SONGS = {each: each for each in ("bbbbbbbbbbb", ONE, "AbCdEfGhIjK")}
FORMS = ("https://www.youtube.com/v/{}", "https://www.youtube.com/live/{}?si=x")
LINKS = {form.format(song): song for song in SONGS for form in FORMS}
SONGS[LINK] = "A-Song~0f0f0f0f"
ACTIONS = ("save", "play_now", "enqueue", "delete", "shelf", "fail", "close", "full")
REFUSED = ("save", "fail", *["full"] * 5, *["close", "fail"] * (int(STARTS) + 1))
BY_LINK = ("shelf", "save", "fail", "delete", "close")


class Runs:
    """The app opened again and again. left has the label and starts of each song, file
    has them as last written, and waiting the songs of a start that was not counted."""

    def __init__(self, folder: Path, live: list[DownloadAudio], /) -> None:
        self.folder, self.live = folder, live
        self.left: dict[str, tuple[str, int]] = {}
        self.running: list[str] = []
        self.waiting: list[str] = []
        self.shelf: list[str] = []
        self.file: list[tuple[str, str, int]] = []
        self.keeper = self.opened(full=False)

    def opened(self, *, full: bool) -> Keeper:
        self.live.clear()
        now, left = 0 if full else 1, self.left.items()
        self.left = {song: (name, n + now) for song, (name, n) in left if n < STARTS}
        self.running, self.waiting = ([], [*self.left]) if full else ([*self.left], [])
        if self.running:
            self.written()
        with pytest.MonkeyPatch.context() as start:
            if full:
                start.setattr(disk, "write", no_room)
            keeper, _ = run.keeper_of(REGISTRY, self.folder)
            run.post_downloads_left(keeper.post)
        keeper.start()
        return keeper

    def written(self) -> None:
        self.file = [(f"youtube:{song}", *each) for song, each in self.left.items()]

    def ask(self, command: str, given: str, song: str, /) -> None:
        name = f"{command} of {given}"
        args = {"youtube_id" if given == SONGS.get(given) else "url": given}
        self.keeper.submit(command, {**args, "title": name}, Role.PC, "").result()
        if song in self.shelf:
            return
        if song not in self.running:
            self.running.append(song)
            self.waiting = [each for each in self.waiting if each != song]
            self.left[song] = (name, 0)
        self.left[song] = (self.left[song][0], 0)
        self.written()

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
            self.written()

    def act(self, name: str, given: str, /) -> None:
        song = LINKS.get(given, given)
        if name in ("close", "full"):
            self.keeper.stop()
            self.keeper = self.opened(full=name == "full")
        elif name == "delete":
            self.keeper.submit(name, {"id": SONGS[song]}, Role.PC, "").result()
            if SONGS[song] in self.shelf:
                self.shelf.remove(SONGS[song])
                self.written()
        elif name in ("shelf", "fail"):
            self.end(name, song)
        else:
            self.ask(name, given, song)

    def check(self) -> None:
        self.keeper.submit("", {}, Role.PC, "").result()
        library = self.keeper.snapshot().state[LibraryState]
        jobs = [(e.id, e.label) for e in library.downloads if e.status == "running"]
        assert jobs == [(f"youtube:{e}", self.left[e][0]) for e in self.running]
        assert [each.ref for each in self.live] == [ref for ref, _ in jobs]
        errors = [(e.id, e.error.key) for e in library.downloads if e.error]
        waiting = [ref for ref, key in errors if key == "download.not_counted"]
        assert waiting == [f"youtube:{song}" for song in self.waiting]
        assert [each.id for each in library.shelf] == self.shelf
        assert [tuple(each.values()) for each in held(self.folder)] == self.file


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch) -> list[DownloadAudio]:
    """What the source was asked for and has not answered."""
    asked: list[DownloadAudio] = []

    def download(effect: DownloadAudio, _emit: Emit, /) -> None:
        asked.append(effect)

    def mixed() -> dict[type[Effect], Executor]:
        storage = executors("run", ("ritmelli.storage",)).items()
        now = {effect: each._replace(rail="sound") for effect, each in storage}
        now[DownloadAudio] = Executor(DownloadAudio, "sound", download)
        return {**executors("mock", EFFECT_PACKAGES), **now}

    monkeypatch.setattr(children, "warm", cold)
    monkeypatch.setattr(run, "download_into", cold)
    monkeypatch.setattr(run, "pedal_of", no_pedal)
    monkeypatch.setattr(run, "mixed_executors", mixed)
    return asked


def test_a_song_asked_for_goes_on_at_each_start_until_its_starts_run_out(
    tmp_path: Path, live: list[DownloadAudio], capsys: pytest.CaptureFixture[str]
) -> None:
    first = [(name, ONE) for name in REFUSED]
    for form in FORMS:
        first += [("save", ONE), *((name, form.format(ONE)) for name in BY_LINK)]
    draw, given = random.Random(1), [*SONGS, *LINKS]
    for evening in range(2):
        runs = Runs(tmp_path / str(evening), live)
        acts = [*first, *(("save", song) for song in SONGS), ("close", LINK)]
        acts += [(draw.choice(ACTIONS), draw.choice(given)) for _ in range(40)]
        for name, song in acts:
            runs.act(name, song)
            runs.check()
        runs.keeper.stop()
    assert "No space left on device" in capsys.readouterr().err


def test_a_start_counts_only_once_the_port_and_the_sound_opened(
    tmp_path: Path, live: list[DownloadAudio], monkeypatch: pytest.MonkeyPatch
) -> None:
    here, at_sound = tmp_path / "Ritmelli", list[Any]()
    quiet(monkeypatch, [])
    open_sound = sound.start

    def opened(post: Emit, setup: SoundSetup, /) -> Callable[[], None]:
        at_sound.append(held(here))
        return open_sound(post, setup)

    monkeypatch.setattr(sound, "start", opened)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    left: Any = {"ref": f"youtube:{ONE}", "label": "One", "starts": 0}
    shelf: Any = {"version": 1, "records": [], "imported": [], "downloads": [left]}
    disk.write(here / "library" / "shelf.json", shelf)
    with socket.create_server((run.HOST, 0)) as other:
        with pytest.raises(OSError, match="attempting to bind"):
            run.served(other.getsockname()[1])
    assert (held(here), live) == ([left], [])
    run.served(0).close()
    assert (at_sound, held(here)) == ([[left]], [{**left, "starts": 1}])
    assert [each.ref for each in live] == [left["ref"]]
