"""The four cases of #3107 and the hold cases about a loss, the notice or the wait, on the
storage code that PYTHONPATH gives. Each case says what it wants and what it got."""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveSettings, SaveTurned
from ritmelli.storage.settings import run

SLICES = (AutoplayState, MixState)
AUTO, LEVEL, VOLUME = "autoplay.on", "mix.auto_level", "mix.volume"
real = {
    "replace": os.replace,
    "fsync": os.fsync,
    "open": Path.open,
    "unlink": Path.unlink,
    "mkstemp": tempfile.mkstemp,
}
results: list[tuple[str, bool]] = []


class World:
    def __init__(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="holds-"))
        self.file = self.folder / "library" / "settings.json"
        self.file.parent.mkdir()
        self.now = 0.0
        self.read_s = self.fsync_s = 0.0
        self.denied: set[str] = set()
        self.on_sleep = self.on_swap = self.on_fsync = self.on_unlink = None
        self.on_mkstemp = self.on_read = None
        self.fsyncs: list[float] = []
        self.swaps: list[float] = []
        self.told: list[bool] = []

    def __enter__(self) -> "World":
        world = self

        def swap(source, target):
            world.swaps.append(world.now)
            if world.on_swap and str(target).endswith("settings.json"):
                world.on_swap()
            return real["replace"](source, target)

        def fsync(descriptor):
            world.fsyncs.append(world.now)
            world.now += world.fsync_s
            real["fsync"](descriptor)
            if world.on_fsync:
                world.on_fsync(os.fstat(descriptor).st_size)

        def opened(path, mode="r", *rest, **named):
            if "r" in mode and path.name in ("settings.json", "config.json"):
                world.now += world.read_s
                if world.on_read:
                    world.on_read(path.name)
                if path.name in world.denied:
                    raise PermissionError(13, "held", str(path))
            return real["open"](path, mode, *rest, **named)

        def unlink(path, *rest, **named):
            if world.on_unlink:
                world.on_unlink()
            return real["unlink"](path, *rest, **named)

        def mkstemp(*rest, **named):
            if world.on_mkstemp:
                world.on_mkstemp()
            return real["mkstemp"](*rest, **named)

        def sleep(seconds):
            world.now += seconds
            if world.on_sleep:
                world.on_sleep()

        self.clock = time.perf_counter, time.monotonic, time.sleep
        os.replace, os.fsync, Path.open = swap, fsync, opened
        Path.unlink, tempfile.mkstemp = unlink, mkstemp
        time.perf_counter = time.monotonic = lambda: world.now
        time.sleep = sleep
        return self

    def __exit__(self, *_):
        os.replace, os.fsync, Path.open = real["replace"], real["fsync"], real["open"]
        Path.unlink, tempfile.mkstemp = real["unlink"], real["mkstemp"]
        time.perf_counter, time.monotonic, time.sleep = self.clock
        shutil.rmtree(self.folder)

    def put(self, values, indent=None) -> None:
        text = json.dumps({"version": 1, "values": values}, indent=indent)
        self.file.write_text(text, "utf-8")

    def values(self):
        return json.loads(self.file.read_text("utf-8"))["values"]

    def edit(self, **changes) -> None:
        now = self.values()
        for name, value in changes.items():
            key = {"auto": AUTO, "level": LEVEL, "volume": VOLUME}[name]
            now.pop(key, None)
            if value is not None:
                now[key] = value
        self.put(now)

    def session(self) -> list:
        run.opened(self.folder, SLICES, State())
        return run.memory[:]

    def save(self, session, name, value) -> str:
        outer = run.memory[:]
        run.memory[:] = session
        try:
            run.save_settings(SaveSettings(name, value), self._emit)
        except OSError as error:
            return type(error).__name__
        finally:
            session[:] = run.memory
            run.memory[:] = outer
        return "saved"

    def _emit(self, event) -> None:
        assert isinstance(event, SaveTurned)
        self.told.append(event.unsaved)

    def start(self) -> tuple:
        hooks = self.on_read, self.denied, self.read_s
        self.on_read, self.denied, self.read_s = None, set(), 0.0
        kept = run.memory[:]
        state, _ = run.opened(self.folder, SLICES, State())
        run.memory[:] = kept
        self.on_read, self.denied, self.read_s = hooks
        return state[MixState].volume, state[AutoplayState].on, state[MixState].auto_level


def refuse(*_):
    raise PermissionError(13, "held by another program")


def full(*_):
    raise OSError(28, "No space left on device")


def case(name, want, got) -> None:
    results.append((name, want == got))
    print(f"{'ok  ' if want == got else 'DIFF'} {name}: want {want!r}, got {got!r}")


def once(step, then=None):
    left = [step]

    def act(*given):
        if left:
            left.pop()(*given)
        elif then:
            then(*given)

    return act


def issue_1() -> None:
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.put({VOLUME: 0.35})
        w.on_swap = lambda: (w.put({VOLUME: 0.4}), refuse())
        said = w.save(a, VOLUME, 0.35)
        case("3107-1 choice lost, told", ("PermissionError", [True], 0.4), (said, w.told, w.start()[0]))
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.put({VOLUME: 0.35})
        w.on_fsync = full
        w.save(a, VOLUME, 0.25)
        w.on_fsync = None
        w.on_swap = lambda: (w.put({VOLUME: 0.4}), refuse())
        w.save(a, VOLUME, 0.4)
        case("3107-1 choice put back, cleared", ([True, False], 0.4), (w.told, w.start()[0]))


def issue_2() -> None:
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.edit(level=False)
        w.save(a, VOLUME, 0.35)
        w.denied = {"settings.json"}
        w.save(a, VOLUME, 0.3)
        w.on_swap = refuse
        w.save(a, LEVEL, False)
        case("3107-2 level off not in the file, told", ([True], True), (w.told, w.start()[2]))


def issue_3() -> None:
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.on_swap = refuse

        def edits():
            if w.now < 0.6:
                w.put({VOLUME: 0.4, "mix.monitor_volume": round(w.now, 2)})

        w.on_fsync = once(lambda _: w.put({VOLUME: 0.4, "mix.monitor_volume": 0.01}))
        w.on_sleep = edits
        w.save(a, VOLUME, 0.35)
        case("3107-3 changed for 0.6 s, at most 1 s", True, w.now <= 1.0 + 1e-9)
        print(f"     {w.now:.3f} s, {len(w.fsyncs)} writes, {len(w.swaps)} swaps")
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.on_swap, w.read_s, w.now = refuse, 0.005, 0.0
        w.save(a, VOLUME, 0.35)
        case("3107-3 reads of 5 ms, at most 1 s and the first read", True, w.now <= 1.005 + 1e-9)
        print(f"     {w.now:.3f} s, {len(w.swaps)} swaps")


def issue_4() -> None:
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.on_fsync = once(
            lambda _: w.edit(level=False),
            once(lambda _: (w.edit(level=None), refuse())),
        )
        said = w.save(a, VOLUME, 0.35)
        case("3107-4 removed setting stays out", ("saved", 0.35, True), (said, *w.start()[::2]))


def one_temporary(w):
    def room():
        if [*w.file.parent.glob("*.tmp")]:
            full()

    return room


def waits() -> None:
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.on_fsync = lambda _: w.put({VOLUME: 0.4, "mix.new": len(w.fsyncs)})
        said = w.save(a, VOLUME, 0.35)
        case("8104511336-1 changed at each write", (True, "TimeoutError"), (max(w.fsyncs) <= 1.0, said))
        print(f"     {w.now:.3f} s, {len(w.fsyncs)} writes")
    for label, unlink in (("8104511336-2 room for one", None), ("8107086170-2 and unlink refused", refuse)):
        with World() as w:
            w.put({VOLUME: 0.4})
            a = w.session()
            w.fsync_s, w.on_mkstemp = 0.009, one_temporary(w)
            w.on_fsync = once(lambda _: w.put({VOLUME: 0.4}, indent=3))
            w.on_unlink = once(unlink) if unlink else None
            said = w.save(a, VOLUME, 0.35)
            case(label, ("saved", 0.35), (said, w.start()[0]))
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.now, w.read_s, w.fsync_s = 0.0, 0.00012, 0.009
        w.on_swap = lambda: refuse() if w.now < 0.995 else None
        said = w.save(a, VOLUME, 0.35)
        case("8107086170-1 held until 0.995 s", ("saved", 0.35), (said, w.start()[0]))
        print(f"     {w.now:.4f} s, {len(w.swaps)} swaps")
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.now, w.read_s, w.fsync_s = 0.0, 0.002, 0.009
        w.on_swap = lambda: refuse() if w.now < 0.998 else None
        changed = once(lambda: w.put({VOLUME: 0.4, "mix.new": 1}))
        w.on_sleep = lambda: changed() if w.now >= 0.985 else None
        said = w.save(a, VOLUME, 0.35)
        first = w.fsyncs[0] + w.fsync_s
        late = [each for each in w.fsyncs[1:] if each > first + 1.0]
        case("8107086170-3 no write starts past the second", [], late)
        print(f"     {said}, {w.now:.4f} s, writes at {[round(e, 4) for e in w.fsyncs]}")


def costs() -> None:
    """The real time of a save that no one holds up, and of what a try takes."""
    folder = Path(tempfile.mkdtemp(prefix="holds-"))
    try:
        run.opened(folder, SLICES, State())
        taken = []
        for n in range(300):
            began = time.perf_counter()
            run.save_settings(SaveSettings(VOLUME, n / 300), lambda _: None)
            taken.append(time.perf_counter() - began)
        print(f"     a save: median {sorted(taken)[150] * 1000:.2f} ms")
    finally:
        shutil.rmtree(folder)


def replays() -> None:
    for label, later in (("changed", True), ("removed", None)):
        for reads in ("both", "first"):
            with World() as w:
                w.put({VOLUME: 0.5})
                a = w.session()
                w.edit(auto=False)
                w.save(a, VOLUME, 0.4)
                w.edit(auto=later)
                w.denied = {"settings.json"}
                if reads == "first":
                    seen = []

                    def one(name):
                        seen.append(name)
                        w.denied = {"settings.json"} if len(seen) == 1 else set()

                    w.on_read = one
                w.save(a, VOLUME, 0.3)
                w.on_read, w.denied = None, set()
                first = w.start()[:2]
                w.save(a, VOLUME, 0.2)
                case(f"8110925179-1 {label}, {reads} refused", ((0.3, True), (0.2, True)), (first, w.start()[:2]))
        with World() as w:
            w.put({VOLUME: 0.4})
            a = w.session()
            w.edit(auto=False)
            w.save(a, VOLUME, 0.35)
            w.edit(auto=later)
            w.on_fsync = full
            w.save(a, VOLUME, 0.3)
            w.on_fsync, w.denied = None, {"settings.json"}
            w.save(a, VOLUME, 0.25)
            w.denied = set()
            w.save(a, VOLUME, 0.2)
            case(f"8129649956-2 {label} after a full disk", (0.2, True), w.start()[:2])


def notices() -> None:
    def copied(w):
        w.put({VOLUME: 0.4})
        a = w.session()
        w.edit(auto=False)
        w.save(a, VOLUME, 0.35)
        w.edit(auto=True)
        w.on_fsync = full
        return a

    with World() as w:
        w.save(copied(w), AUTO, False)
        case("8129649956-1 off on a full disk, told", ([True], True), (w.told, w.start()[1]))
    with World() as w:
        a = copied(w)
        w.save(a, VOLUME, 0.25)
        w.save(a, VOLUME, 0.35)
        case("8129649956-1 volume put back, cleared", [True, False], w.told)
    for label, denied in (("config never read", True), ("config refused later", False)):
        with World() as w:
            w.put({VOLUME: 0.4})
            (w.file.parent / "config.json").write_text('{"auto": false}', "utf-8")
            a = w.session()
            w.on_mkstemp = refuse
            w.denied = {"config.json"} if denied else set()
            w.save(a, AUTO, True)
            w.denied = {"config.json"}
            w.save(a, VOLUME, 0.25)
            w.save(a, VOLUME, 0.4)
            case(f"8132815764-1 {label}", ([True], False), (w.told, w.start()[1]))
    with World() as w:
        w.put({VOLUME: 0.4})
        old = w.file.parent / "config.json"
        old.write_text('{"auto": false}', "utf-8")
        a = w.session()
        w.save(w.session(), AUTO, False)
        old.unlink()
        w.on_mkstemp = refuse
        w.save(a, VOLUME, 0.25)
        w.denied = {"settings.json"}
        w.save(a, VOLUME, 0.4)
        case("8132815764-2 put back unread, cleared", ([True, False], (0.4, False)), (w.told, w.start()[:2]))


def sessions() -> None:
    for step_3 in (True, False):
        for refused in (False, True):
            with World() as w:
                w.put({VOLUME: 0.4})
                a, b = w.session(), w.session()
                w.save(b, VOLUME, 0.35)
                w.save(b, AUTO, False)
                w.save(b, AUTO, True)
                hook = once(lambda: w.save(b, AUTO, False))
                w.on_mkstemp = hook
                w.save(a, VOLUME, 0.35)
                if step_3:
                    w.save(b, AUTO, True)
                w.denied = {"settings.json"} if refused else set()
                w.save(a, VOLUME, 0.25)
                w.denied = set()
                w.save(a, VOLUME, 0.2)
                number = "2951-1" if refused else "8135306829"
                label = "B wrote on last" if step_3 else "B wrote off last"
                case(f"{number} {label}{', reads refused' if refused else ''}", (0.2, step_3), w.start()[:2])
    with World() as w:
        w.put({VOLUME: 0.4})
        (w.file.parent / "config.json").write_text('{"auto": false}', "utf-8")
        a, b = w.session(), w.session()
        w.save(b, VOLUME, 0.35)
        w.save(b, AUTO, True)
        w.save(a, VOLUME, 0.35)
        w.save(b, AUTO, False)
        w.on_fsync = full
        w.save(a, VOLUME, 0.30)
        w.on_fsync = None
        w.save(b, AUTO, True)
        w.on_fsync = full
        w.save(a, VOLUME, 0.28)
        w.on_fsync, w.denied = None, {"settings.json"}
        w.save(a, VOLUME, 0.25)
        w.denied = set()
        w.save(a, VOLUME, 0.2)
        case("2971-1 on kept after two full disks, reads refused", (0.2, True), w.start()[:2])
    for old, on in ((None, True), ('{"auto": false}', False)):
        with World() as w:
            w.put({VOLUME: 0.4})
            if old:
                (w.file.parent / "config.json").write_text(old, "utf-8")
            a, b = w.session(), w.session()
            w.save(b, VOLUME, 0.35)
            w.save(b, AUTO, not on)
            w.save(a, VOLUME, 0.35)

            def replaced(_):
                w.on_fsync = None
                w.save(b, AUTO, on)
                w.denied = {"settings.json"}

            w.on_fsync = replaced
            w.save(a, VOLUME, 0.25)
            w.denied = set()
            w.save(a, VOLUME, 0.2)
            case(f"3006 B wrote {on} during the write, reads refused", (0.2, on), w.start()[:2])


for group in (costs, issue_1, issue_2, issue_3, issue_4, waits, replays, notices, sessions):
    group()
bad = [name for name, ok in results if not ok]
print(f"{len(results)} cases, {len(bad)} differ: {bad}")
print("code:", Path(run.__file__).parents[3])
sys.exit(bool(bad))
