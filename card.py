import json, os, sys, tempfile, time
from contextlib import contextmanager, suppress
from dataclasses import replace
from pathlib import Path

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Snapshot
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio, DownloadFailed
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run

SONG = "dQw4w9WgXcQ"
NAME = f"{SONG}.webm"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
AUDIO, BACKUP = b"the song", b"a file of the person"
ASKS = {"id": {"youtube_id": SONG}, "link": {"url": "https://downloads.example.com/song.mp3"}}
asked = []
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "sound", lambda effect, _: asked.append(effect))
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: fakes


@contextmanager
def held(path, *calls, only=0):
    """Another program holds path: each of the calls fails, or only the nth."""
    real, seen = {call: getattr(Path, call) for call in calls}, []

    def refusing(call):
        def tried(self, *args, **given):
            if self == path:
                seen.append(call)
                if only in (0, len(seen)):
                    raise PermissionError(13, "held by another program")
            return real[call](self, *args, **given)

        return tried

    for call in calls:
        setattr(Path, call, refusing(call))
    try:
        yield
    finally:
        for call in calls:
            setattr(Path, call, real[call])


class App:
    def __init__(self, folder):
        self.folder, here = folder, folder / "library"
        self.audio, self.mark = here / NAME, here / f"{NAME}.deleted"
        self.shelf = here / "shelf.json"
        asked.clear()
        here.mkdir()
        self.audio.write_bytes(AUDIO)
        self.shelf.write_text(json.dumps({"version": 1, "records": [ROW], "imported": []}))

    def open(self):
        self.keeper, _ = run.keeper_of(REGISTRY, self.folder)
        if left := getattr(run, "post_downloads_left", None):
            left(self.keeper)
        self.keeper.start()

    def starts(self, count):
        for _ in range(count):
            self.open()
            self.keeper.stop()

    def ask(self, command, **args):
        assert self.keeper.submit(command, args, Role.PC, "").result().error is None

    def delete(self, how):
        self.open()
        if how == "analyzing":
            rev, state = self.keeper.snapshot()
            self.keeper._now = Snapshot(rev, state.put(replace(state[LibraryState], analyzing=SONG)))
        elif how == "playing":
            self.ask("play_now", youtube_id=SONG)
            while self.keeper.snapshot().state[PlaybackState].status != "playing":
                time.sleep(0.01)
        self.ask("delete", id=SONG)
        while not self.saved():
            time.sleep(0.01)

    def saved(self):
        """The disk has the shelf without the song."""
        with suppress(OSError):
            return SONG not in self.shelf.read_text()

    def there(self, path=None):
        path = path or self.audio
        return path.read_bytes() if path.exists() else None


def defect(app, how):
    app.delete(how)
    app.keeper.stop()
    assert app.there() == AUDIO
    app.starts(1)
    return app.there(), None


def saved_again(app):
    app.delete("playing")
    app.ask("save", youtube_id=SONG)
    app.keeper.stop()
    app.starts(4)
    return app.there(), AUDIO


def hold_1(app, read):
    app.delete("playing")
    app.keeper.stop()
    app.audio.write_bytes(BACKUP)
    os.utime(app.audio, (1e9, 1e9))
    with held(app.mark, "open", only=read):
        app.starts(1)
    app.starts(3)
    return app.there(), BACKUP


def hold_2(app, by, calls, starts):
    app.delete("playing")
    with held(app.mark, *calls):
        app.ask("save", **ASKS[by])
        while not asked:
            time.sleep(0.01)
        if starts:
            app.keeper.post(DownloadFailed(asked[-1], "gone"))
        app.keeper.stop()
        app.starts(starts)
    app.starts(1)
    return app.there(), AUDIO


def hold_3(app):
    app.audio.rename(app.mark)
    app.delete("idle")
    app.keeper.stop()
    app.starts(1)
    return app.there(app.mark), AUDIO


cases = [(f"the defect, {how}: gone after a start", defect, how) for how in ("playing", "analyzing")]
cases += [("saved again: there after 4 starts", saved_again)]
cases += [(f"hold 1, read {n} of .deleted refused at the start: the backup stays", hold_1, n) for n in (1, 2, 3, 4)]
for by in ASKS:
    for calls in (("unlink",), ("unlink", "open")):
        said = f"hold 2, saved again by {by} with .deleted held ({' and '.join(calls)} refused)"
        cases += [(f"{said}, closed at once: the file stays", hold_2, by, calls, 0)]
        cases += [(f"{said}, also over 5 starts, the download failed: the file stays", hold_2, by, calls, 5)]
cases += [("hold 3, the audio renamed to .deleted, then its record deleted: the renamed file stays", hold_3)]
wrong = 0
for said, case, *given in cases:
    with tempfile.TemporaryDirectory() as made:
        got, wanted = case(App(Path(made)), *given)
    wrong += got != wanted
    print("PASS" if got == wanted else "FAIL", said)
print(f"{len(cases)} cases, {wrong} failed")
sys.exit(wrong > 0)
