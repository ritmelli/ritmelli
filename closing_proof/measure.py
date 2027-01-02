"""How long the app takes to close, and its cleanup alone, with the real sound (no sound card) over the real storage.
Run from the root of a tree: python measure.py <ffmpeg> <rounds> <seed>. It prints one JSON line per round."""
import contextlib, ctypes, io, json, os, shutil, statistics, sys, tempfile, time, types, wave
from pathlib import Path

WINDOWS = sys.platform == "win32"
FFMPEG, ROUNDS, SEED = Path(sys.argv[1]).resolve(), int(sys.argv[2]), int(sys.argv[3])


def no_card(*_):
    raise OSError("this machine has no sound card")


if not WINDOWS:
    sys.modules["sounddevice"] = types.SimpleNamespace(query_hostapis=no_card, query_devices=no_card, PortAudioError=OSError)

from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import executors
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.ffmpeg.run import FileLoudness
from ritmelli.ports.sound_device import start as sound_start
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf import run as shelf
from ritmelli.transports import run

SONG = "dQw4w9WgXcQ"
NAME = f"{SONG}.webm"
children.warm = run.pedal_of = lambda *_: None
sound_start.chain_of = lambda: lambda _preset: "missing"
if not WINDOWS:
    nothing = lambda *_, **__: lambda *_: None
    sound_start.above_normal = sound_start.opened_ring = sound_start.open_live = lambda *_: None
    sound_start.sound_thread = sound_start.start_volume = sound_start.watch = nothing
which = shutil.which
shutil.which = lambda name, *more, **given: str(FFMPEG) if name == "ffmpeg" else which(name, *more, **given)
mixed = run.mixed_executors
run.mixed_executors = lambda: {**mixed(), **executors("mock", ("ritmelli.sources",))}

import random

import ritmelli.features.library.delete as delete

delete.in_use = lambda *_: True
keepers, took = [], {}
keeper_of = run.keeper_of


def keeping(*given):
    made = keeper_of(*given)
    keepers.append(made[0])
    return made


run.keeper_of = keeping
real_end = getattr(shelf, "end_deletions", None)


def end_deletions():
    began = time.perf_counter()
    real_end()
    took["cleanup"] = (time.perf_counter() - began) * 1000


if real_end:
    shelf.end_deletions = end_deletions
SONG_BYTES = os.urandom(4 * 2**20)
unlink = Path.unlink


def round_of(base, files, deletes, held):
    here = base / "Ritmelli" / "library"
    names = [f"song{n:07}.webm" for n in range(files)]
    going = names[:deletes]
    for name in going:
        if not (here / name).exists():
            (here / name).write_bytes(SONG_BYTES)
        (here / f"{name}.deleted").unlink(missing_ok=True)
    rows = [{"id": n.removesuffix(".webm"), "title": "One song of the shelf", "added": "2000", "youtube_id": n[:11], "duration": 200.0, "file": n} for n in names]
    (here / "shelf.json").write_text(json.dumps({"version": 1, "records": rows, "imported": []}))
    folder.base = lambda: base
    took.clear(), keepers.clear(), children.stopped.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        running = run.served(0)
    for name in going:
        error = keepers[0].submit("delete", {"id": name.removesuffix(".webm")}, Role.PC, "").result().error
        assert error is None, error
    while len(shelf.memory[0].pending) < deletes:
        time.sleep(0.005)
    time.sleep(0.2)
    handles = []
    if held and WINDOWS:
        handles = [open(here / name, "rb") for name in going]
    elif held:

        def refusing(path, missing_ok=False):
            if path.name in going:
                raise PermissionError(13, "held by another program")
            return unlink(path, missing_ok)

        Path.unlink = refusing
    began = time.perf_counter()
    running.close()
    whole = (time.perf_counter() - began) * 1000
    Path.unlink = unlink
    for each in handles:
        each.close()
    there = {each.name for each in here.iterdir()}
    left = [sum(name + end in there for name in going) for end in ("", ".deleted")]
    wanted = [0, 0] if real_end and not held else [deletes, deletes]
    assert left == wanted, (files, deletes, held, left, wanted)
    return {"close": whole, "cleanup": took.get("cleanup")}


CASES = {
    "the folder empty": (0, 0, False),
    "2000 files, none to delete": (2000, 0, False),
    "2000 files, 1 to delete": (2000, 1, False),
    "2000 files, 20 to delete": (2000, 20, False),
    "2000 files, 1 to delete, held": (2000, 1, True),
    "2000 files, 20 to delete, held": (2000, 20, True),
}
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    bases = {files: Path(made) / str(files) for files in (0, 2000)}
    for files, base in bases.items():
        (base / "Ritmelli" / "library").mkdir(parents=True)
        for n in range(files):
            (base / "Ritmelli" / "library" / f"song{n:07}.webm").write_bytes(SONG_BYTES[:4096])
    round_of(bases[0], 0, 0, False)
    order = [*CASES] * ROUNDS
    random.Random(SEED).shuffle(order)
    for case in order:
        files, deletes, held = CASES[case]
        got = round_of(bases[files], files, deletes, held)
        print(json.dumps({"tree": "head" if real_end else "main", "case": case, **got}), flush=True)
