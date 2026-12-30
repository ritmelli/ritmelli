import json, os, sys, tempfile, time, wave
from dataclasses import replace
from pathlib import Path

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.ffmpeg.run import decoder
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run

SONG = "dQw4w9WgXcQ"
NAME = f"{SONG}.webm"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
OLD_DATE = 10**18
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "sound", lambda *_: None)
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: fakes


def opened(folder):
    keeper, setup = run.keeper_of(REGISTRY, folder)
    keeper.start()
    return keeper, setup


def ask(keeper, command, **args):
    error = keeper.submit(command, args, Role.PC, "").result().error
    assert error is None, error


def there(here):
    return sorted(e.name for e in here.iterdir() if e.name != "shelf.json")


def reads(ffmpeg):
    alive = ffmpeg._child.wait(0) is None
    assert alive, "ffmpeg ended too soon"
    return alive


for how in ("playing", "analyzing"):
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        here = folder / "library"
        here.mkdir()
        audio = here / NAME
        with wave.open(str(audio), "wb") as sound:
            sound.setparams((2, 2, 48000, 0, "NONE", ""))
            sound.writeframes(os.urandom(4 * 48000 * 120))
        os.utime(audio, ns=(OLD_DATE, OLD_DATE))
        (here / "shelf.json").write_text(json.dumps({"version": 1, "records": [ROW], "imported": []}))
        ffmpeg = decoder(Path(sys.argv[1]).resolve())(str(audio), 0.0)
        try:
            assert ffmpeg.read(4800) is not None
            keeper, _ = opened(folder)
            if how == "analyzing":
                rev, state = keeper.snapshot()
                keeper._now = Snapshot(rev, state.put(replace(state[LibraryState], analyzing=SONG)))
            else:
                ask(keeper, "play_now", youtube_id=SONG)
                while keeper.snapshot().state[PlaybackState].status != "playing":
                    time.sleep(0.01)
            ask(keeper, "delete", id=SONG)
            keeper.stop()
            date = audio.stat().st_mtime_ns
            print(f"{how}: deleted while ffmpeg reads ({reads(ffmpeg)}), app closed: {there(here)}")
            print(f"  date before {OLD_DATE}, now {date}, in the .deleted file {(here / f'{NAME}.deleted').read_text()}")
            assert date != OLD_DATE and json.loads((here / f"{NAME}.deleted").read_text()) == date

            keeper, _ = opened(folder)
            shelf = keeper.snapshot().state[LibraryState].shelf
            keeper.stop()
            print(f"  a start with ffmpeg reading ({reads(ffmpeg)}): {there(here)}, shelf {shelf}")
            assert there(here) == [NAME, f"{NAME}.deleted"] and shelf == ()
            try:
                audio.unlink()
                raise AssertionError("the file was not held")
            except PermissionError as error:
                print(f"  a delete by hand is refused: {error.strerror} (winerror {error.winerror})")
            reads(ffmpeg)
        finally:
            ffmpeg.close()
        opened(folder)[0].stop()
        print(f"  the start after ffmpeg ended: {there(here)}")
        assert there(here) == []
print("PASS")
