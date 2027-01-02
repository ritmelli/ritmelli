import contextlib, ctypes, io, json, os, shutil, sys, tempfile, time, types, wave
from collections import Counter
from pathlib import Path

WINDOWS = sys.platform == "win32"
FFMPEG, ROUNDS = str(Path(sys.argv[1]).resolve()), int(sys.argv[2])


def no_card(*_):
    raise OSError("this machine has no sound card")


if not WINDOWS:
    sys.modules["sounddevice"] = types.SimpleNamespace(query_hostapis=no_card, query_devices=no_card, PortAudioError=OSError)

from ritmelli.audio import run as audio
from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import executors
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.sound_device import start as sound
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run

SONG = "dQw4w9WgXcQ"
NAME = f"{SONG}.webm"
which, mixed, keeper_of, children_close = shutil.which, run.mixed_executors, run.keeper_of, children.close
keepers, seen = [], []
shutil.which = lambda name, *more, **given: FFMPEG if name == "ffmpeg" else which(name, *more, **given)
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: {**mixed(), **executors("mock", ("ritmelli.sources",))}
sound.chain_of = lambda: lambda _: "missing"
if not WINDOWS:
    sound.above_normal = sound.opened_ring = sound.open_live = lambda *_: None
    sound.sound_thread = sound.start_volume = sound.watch = lambda *_: lambda *_: None


def keeping(*given):
    made = keeper_of(*given)
    keepers.append(made[0])
    return made


def look(path):
    """held: something has it open, and on Windows that refuses its delete."""
    if WINDOWS:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = ctypes.c_void_p
        handle = kernel.CreateFileW(ctypes.c_wchar_p(str(path)), 0x10000, 7, None, 3, 0x80, None)
        if handle != ctypes.c_void_p(-1).value:
            kernel.CloseHandle(ctypes.c_void_p(handle))
            return "free"
        return {2: "gone", 32: "held"}.get(ctypes.get_last_error(), "refused")
    for each in Path("/proc").glob("[0-9]*/fd/*"):
        with contextlib.suppress(OSError):
            if os.readlink(each) == str(path):
                return "held"
    return "free" if path.exists() else "gone"


def last_step():
    seen.append(look(audio_file))
    children_close()


run.keeper_of, children.close = keeping, last_step


def until(true, step=0.005):
    end = time.monotonic() + 30
    while not true():
        assert time.monotonic() < end, "not in 30 s"
        time.sleep(step)


def read_by(alive):
    """False when the child ended with no read: on Windows a look can refuse its open. Then the round starts over."""
    until(lambda: not alive() or look(audio_file) == "held", 0.1)
    return bool(alive())


def round_of(case, base):
    global audio_file
    here = base / "Ritmelli" / "library"
    here.mkdir(parents=True)
    audio_file = here / NAME
    os.link(master, audio_file)
    row = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME, "lufs": -10.0}
    (here / "shelf.json").write_text(json.dumps({"version": 1, "records": [row], "imported": []}))
    folder.base = lambda: base
    seen.clear(), keepers.clear(), children.stopped.clear()
    running = run.served(0)
    now = lambda kind: keepers[0].snapshot().state[kind]
    ask = lambda command, **args: keepers[0].submit(command, args, Role.PC, "").result()
    good, measured = True, []
    if "plays" in case:
        ask("play", id=SONG)
        until(lambda: now(PlaybackState).status == "playing")
    if "analysis" in case:
        running.post(AnalysisAsked(now(LibraryState).shelf[0]))
        until(lambda: analysis._running)
        good = read_by(lambda: analysis._running)
    if "loudness" in case:
        audio._attached.measure_file(str(audio_file), measured.append)
        good = read_by(lambda: not measured)
    time.sleep("plays" in case and case != "plays" and 2)
    ask("delete", id=SONG)
    began = time.perf_counter()
    running.close()
    took = (time.perf_counter() - began) * 1000
    left = [each.name.removeprefix(SONG) for each in here.iterdir() if each.suffix != ".json"]
    return good and (seen[0], " and ".join(sorted(left)) or "nothing", took)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    master = Path(made) / "master.webm"
    with wave.open(str(master), "wb") as written:
        written.setparams((2, 2, 48000, 0, "NONE", ""))
        minute = os.urandom(4 * 48000 * 60)
        for _ in range(30):
            written.writeframes(minute)
    for case in ("plays", "analysis", "loudness", "plays, analysis", "plays, analysis, loudness"):
        rows = []
        for n in range(3 * ROUNDS):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                got = len(rows) < ROUNDS and round_of(case, Path(made) / f"{case}{n}")
            rows += [got] if got else []
        said = [dict(Counter(each[i] for each in rows)) for i in (0, 1)]
        print(f"{case}: {len(rows)} rounds; the file once the sound closed {said[0]}; left {said[1]}; the slowest closing {max(each[2] for each in rows):.0f} ms", flush=True)
