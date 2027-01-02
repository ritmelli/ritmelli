"""The real app, its sound, its ffmpeg and its analysis, with no sound card: a song is deleted while they read its file,
and the app closes. Run from the root of a tree: python readers.py <ffmpeg> <rounds> [mode] [case...]. It works on main
too, which has no end_deletions. The modes try a fix: wait waits for each child that the closing ends; first does it and
ends the analysis before the sound; top ends it before all else; job waits for each process of its job."""
import contextlib, ctypes, io, json, os, shutil, statistics, sys, tempfile, time, types, wave
from pathlib import Path

WINDOWS = sys.platform == "win32"
FFMPEG, ROUNDS = Path(sys.argv[1]).resolve(), int(sys.argv[2])
MODES = {"wait", "first", "top", "job"} & {*sys.argv[3:]}
WAIT, ONLY = bool(MODES), [each for each in sys.argv[3:] if each not in MODES]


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
keepers, seen, killed = [], {}, []
keeper_of = run.keeper_of


def keeping(*given):
    made = keeper_of(*given)
    keepers.append(made[0])
    return made


run.keeper_of = keeping
if WINDOWS:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]


def state_of(path):
    """gone, free, or held: something has it open so that Windows refuses to delete it. On Linux, held is only open."""
    if WINDOWS:
        handle = kernel.CreateFileW(str(path), 0x10000, 7, None, 3, 0x80, None)
        if handle not in (None, ctypes.c_void_p(-1).value):
            kernel.CloseHandle(handle)
            return "free"
        error = ctypes.get_last_error()
        return {2: "gone", 32: "held"}.get(error, f"error {error}")
    if not path.exists():
        return "gone"
    for each in Path("/proc").glob("[0-9]*/fd/*"):
        try:
            if os.readlink(each) == str(path):
                return "held"
        except OSError:
            pass
    return "free"


def children_close():
    """As the sound has closed: right before the cleanup."""
    seen["state"], seen["at"] = state_of(AUDIO), time.perf_counter()
    real_close()
    seen["cleanup"] = time.perf_counter()


real_close, children.close = children.close, children_close
real_stop, real_measures = analysis._stop, FileLoudness.stop


def processes(child):
    """A handle of each process of the job of the child."""
    if "job" not in MODES or not WINDOWS:
        return []
    ids = (ctypes.c_size_t * 64)()
    plain = child.target._kernel
    plain.QueryInformationJobObject(child.target.handle, 3, ids, ctypes.sizeof(ids), None)
    return [ctypes.c_void_p(plain.OpenProcess(0x100000, False, pid)) for pid in ids[1:] if pid]


def stop_analysis():
    alive = [*analysis._running]
    handles = [each for child in alive for each in processes(child)]
    effect = real_stop()
    killed.extend(("analysis", time.perf_counter()) for _ in alive)
    if WAIT:
        for child in alive:
            child.wait(1.0)
    for each in handles:
        alive[0].target._kernel.WaitForSingleObject(each, 1000)
        alive[0].target._kernel.CloseHandle(each)
    return effect


def stop_measures(self):
    alive = [child for child in self._children.values() if child.wait(0) is None]
    real_measures(self)
    killed.extend(("loudness", time.perf_counter()) for _ in alive)
    if WAIT:
        for child in alive:
            child.wait(1.0)


analysis._stop, FileLoudness.stop = stop_analysis, stop_measures
real_end = getattr(shelf, "end_deletions", None)


def end_deletions():
    began = time.perf_counter()
    real_end()
    seen["took"] = (time.perf_counter() - began) * 1000


if real_end:
    shelf.end_deletions = end_deletions
if "first" in MODES:
    start = sound_start.start

    def started(*given):
        stop = start(*given)
        return lambda: (analysis.close(), stop())

    sound_start.start = started


def until(what, true, seconds=30, step=0.005):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, f"{what}: not in {seconds} s"
        time.sleep(step)


def reading(alive):
    """Waits until a child reads the file. A look of state_of() can refuse the open of that child on Windows: then it ends,
    and the round starts over."""
    until("something reads", lambda: not alive() or state_of(AUDIO) == "held", step=0.1)
    return alive()


def round_of(case, base):
    global AUDIO
    data = base / "Ritmelli"
    here = data / "library"
    here.mkdir(parents=True)
    AUDIO = here / NAME
    os.link(MASTER, AUDIO)
    row = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
    if "loudness" not in case:
        row["lufs"] = -10.0
    (here / "shelf.json").write_text(json.dumps({"version": 1, "records": [row], "imported": []}))
    folder.base = lambda: base
    seen.clear(), killed.clear(), keepers.clear(), children.stopped.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        running = run.served(0)
    keeper = keepers[0]
    now = lambda kind: keeper.snapshot().state[kind]

    def ask(command, **args):
        error = keeper.submit(command, args, Role.PC, "").result().error
        assert error is None, error

    if "deck" in case:
        ask("play", id=SONG)
        until("playing", lambda: now(PlaybackState).status == "playing")
    if "analysis" in case:
        running.post(AnalysisAsked(now(LibraryState).shelf[0]))
        until("the analysis opened", lambda: analysis._running)
        if "deck" in case:
            time.sleep(1.5)
        elif not reading(lambda: analysis._running):
            running.close()
            return None
    if case == "measure":
        ended = []
        audio._attached.measure_file(str(AUDIO), ended.append)
        if not reading(lambda: not ended):
            running.close()
            return None
    ask("delete", id=SONG)
    there = state_of(AUDIO)
    began = time.perf_counter()
    if "top" in MODES:
        analysis.close()
    running.close()
    took = (time.perf_counter() - began) * 1000
    left = sorted(each.name.removeprefix(SONG) for each in here.iterdir() if each.suffix != ".json")
    ended = time.perf_counter()
    while state_of(AUDIO) == "held" and time.perf_counter() < ended + 5:
        time.sleep(0.001)
    free = (time.perf_counter() - seen["cleanup"]) * 1000
    ends = {name: round((seen["at"] - at) * 1000, 1) for name, at in killed}
    return there, seen["state"], left, took, seen.get("took"), ends, free


CASES = ("deck", "deck+loudness", "analysis", "measure", "deck+analysis", "deck+loudness+analysis")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    MASTER = Path(made) / "master.webm"
    minute = os.urandom(4 * 48000 * 60)
    with wave.open(str(MASTER), "wb") as sound:
        sound.setparams((2, 2, 48000, 0, "NONE", ""))
        for _ in range(30):
            sound.writeframes(minute)
    print(f"{ROUNDS} rounds of each, {[*MODES]}, head={real_end is not None}, {sys.platform}", flush=True)
    for case in CASES:
        if ONLY and case not in ONLY:
            continue
        rows, tries = [], 0
        while len(rows) < ROUNDS and tries < 3 * ROUNDS:
            got, tries = round_of(case, Path(made) / f"{case}-{tries}"), tries + 1
            rows += [got] if got else []
        count = lambda values: {str(each): [str(v) for v in values].count(str(each)) for each in values}
        print(f"== {case}, {len(rows)} rounds of {tries} tries")
        print(f"   at the delete {count([r[0] for r in rows])}; once the sound closed {count([r[1] for r in rows])}; files left {count([r[2] for r in rows])}")
        ms = lambda values: f"median {statistics.median(values):.1f}, worst {max(values):.1f}"
        print(f"   close() {ms([r[3] for r in rows])} ms" + (f"; the cleanup {ms([r[4] for r in rows])} ms" if real_end else ""))
        for name in ("analysis", "loudness"):
            if gaps := [r[5][name] for r in rows if name in r[5]]:
                print(f"   {name} still ran in {len(gaps)}: from its kill to the cleanup {ms(gaps)}, least {min(gaps)} ms")
        late = [r[6] for r in rows if r[1] == "held"]
        if late:
            print(f"   held at the cleanup in {len(late)}: free after it, {ms(late)} ms", flush=True)
