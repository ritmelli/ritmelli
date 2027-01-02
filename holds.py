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
from ritmelli.features.library.state import Record
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings, SaveShelf, SaveTurned
from ritmelli.storage.settings import run
from ritmelli.storage.shelf import run as shelf

SLICES = (AutoplayState, MixState)
AUTO, LEVEL, VOLUME = "autoplay.on", "mix.auto_level", "mix.volume"
real = {
    "replace": os.replace,
    "fsync": os.fsync,
    "open": Path.open,
    "unlink": Path.unlink,
    "mkstemp": tempfile.mkstemp,
    "link": os.link,
}
results: list[tuple[str, bool]] = []


class World:
    def __init__(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="holds-"))
        self.file = self.folder / "library" / "settings.json"
        self.file.parent.mkdir()
        self.now = 0.0
        self.read_s = self.fsync_s = self.swap_s = self.oversleep_s = 0.0
        self.refused: tuple[str, ...] = ("settings.json",)
        self.denied: set[str] = set()
        self.on_sleep = self.on_swap = self.on_fsync = self.on_unlink = None
        self.on_mkstemp = self.on_read = self.on_link = None
        self.probing = False
        self.reads: list[str] = []
        self.fsyncs: list[float] = []
        self.swaps: list[float] = []
        self.told: list[bool] = []

    def __enter__(self) -> "World":
        world = self

        def swap(source, target):
            world.swaps.append(world.now)
            world.now += world.swap_s
            world.probing = str(source) == str(target)
            if world.on_swap and str(target).endswith(world.refused):
                world.on_swap()
            return real["replace"](source, target)

        def link(source, target):
            if world.on_link:
                world.on_link()
            return real["link"](source, target)

        def fsync(descriptor):
            world.fsyncs.append(world.now)
            world.now += world.fsync_s
            real["fsync"](descriptor)
            if world.on_fsync:
                world.on_fsync(os.fstat(descriptor).st_size)

        def opened(path, mode="r", *rest, **named):
            if "r" in mode and path.name.startswith(("settings.", "config.json")):
                world.reads.append(path.name)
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
            world.now += seconds + world.oversleep_s
            if world.on_sleep:
                world.on_sleep()

        self.clock = time.perf_counter, time.monotonic, time.sleep
        os.replace, os.fsync, Path.open, os.link = swap, fsync, opened, link
        Path.unlink, tempfile.mkstemp = unlink, mkstemp
        time.perf_counter = time.monotonic = lambda: world.now
        time.sleep = sleep
        return self

    def __exit__(self, *_):
        os.replace, os.fsync, Path.open = real["replace"], real["fsync"], real["open"]
        os.link = real["link"]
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

    def damage(self, content: bytes) -> None:
        with real["open"](self.file, "wb") as file:
            file.write(content)

    def copies(self) -> list[bytes]:
        found = []
        for path in sorted(self.file.parent.glob("settings.unopened-*.json")):
            with real["open"](path, "rb") as file:
                found.append(file.read())
        return found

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


def clock_3171() -> None:
    for label, count, oversleep in (("70th", 70, 0.0), ("each from the 40th", 40, 0.0), ("70th, sleeps of 12 ms", 70, 0.002)):
        with World() as w:
            w.put({VOLUME: 0.4})
            a = w.session()
            w.now, w.swap_s, w.oversleep_s = 0.0, 0.005, oversleep

            def swap():
                if len(w.swaps) == count or label.startswith("each") and len(w.swaps) > count:
                    w.put({VOLUME: 0.4, LEVEL: False, "mix.new": len(w.swaps)})
                refuse()

            w.on_swap = swap
            said = w.save(a, VOLUME, 0.35)
            late = [round(each, 4) for each in w.fsyncs[1:] if each > w.fsyncs[0] + 1.0]
            ends = 0.99 <= round(w.now, 6) <= 1.0 + 2 * 0.005 + oversleep
            case(f"3171-1 swaps of 5 ms, changed at the {label}", ("PermissionError", True, []), (said, ends, late))
            print(f"     {w.now:.3f} s, {len(w.swaps)} swaps, {len(w.fsyncs)} writes")
    for held in (0.9, 0.995):
        with World() as w:
            w.put({VOLUME: 0.4})
            a = w.session()
            w.now, w.read_s, w.fsync_s, w.swap_s = 0.0, 0.00012, 0.009, 0.005
            w.on_swap = lambda: refuse() if w.now - w.swap_s < held else None
            said = w.save(a, VOLUME, 0.35)
            case(f"3171-1 swaps of 5 ms, held until {held} s", ("saved", 0.35), (said, w.start()[0]))
            print(f"     {w.now:.4f} s, {len(w.swaps)} swaps")
    with World() as w:
        w.put({VOLUME: 0.4})
        a = w.session()
        w.now = 0.0

        def slow(_):
            if len(w.fsyncs) == 1:
                w.put({VOLUME: 0.4, "mix.new": 1})
            else:
                w.now += 1.5

        w.on_fsync = slow
        said = w.save(a, VOLUME, 0.35)
        case("3171-1 a rewrite of 1.5 s still gets its swap", ("saved", 0.35), (said, w.start()[0]))
    for name in ("shelf.json", "tempos.json"):
        with World() as w:
            shelf.opened(w.folder, State())
            w.refused, w.swap_s, w.on_swap, w.swaps[:] = (name,), 0.005, refuse, []
            try:
                if name == "shelf.json":
                    shelf.save_shelf(SaveShelf((Record("r1", "One", None, None, None, None, "2000"),)), lambda _: None)
                else:
                    disk.write(w.file.parent / name, {})
            except PermissionError:
                pass
            case(f"3171-1 {name} keeps its 100 tries with swaps of 5 ms", 100, len(w.swaps))


def equals_3171() -> None:
    for name, at, mine, other in ((LEVEL, 2, False, 0), (VOLUME, 0, 1, True), (VOLUME, 0, 0, False), (AUTO, 1, False, 0.0)):
        for first, last in ((mine, other), (other, mine)):
            with World() as w:
                w.put({name: first})
                a = w.session()
                w.on_swap = lambda: (w.put({name: last}), refuse())
                w.save(a, name, mine)
                behind = w.start()[at] != mine
                case(f"3171-2 {name} {first!r} then {last!r}", behind, bool(w.told and w.told[-1]))


CUT = b'{"version": 1, "val'
NEWER = b'{"version": 2, "values": {"mix.volume": 0.9}}'
UNREAD = {"settings.json"}


def damaged(w, *contents):
    """A run that opened a good file, and then each content, with a save over it."""
    w.put({VOLUME: 0.4})
    a = w.session()
    for content in contents:
        w.damage(content)
        w.save(a, VOLUME, 0.3)
    return a


def new_file_refused(w, times=10**6):
    """The refusals of the swap that the swap of the file with itself does not see."""
    left = [times]

    def swap():
        if not w.probing and left[0]:
            left[0] -= 1
            refuse()

    return swap


def copies_2722() -> None:
    with World() as w:
        a = damaged(w, CUT, NEWER, CUT, b"", CUT + b" ")
        w.save(a, VOLUME, 0.2)
        want = [CUT, NEWER, b"", CUT + b" "]
        case("2722 each content once, and none of the app's own", want, w.copies())
    for label, unread in (("a good file", False), ("a file no one can read", True)):
        with World() as w:
            a = damaged(w)
            w.damage(CUT)
            w.denied = UNREAD if unread else set()
            w.on_swap = new_file_refused(w, 7)
            w.on_read = lambda name: w.denied.add(name) if "unopened" in name else None
            said = w.save(a, VOLUME, 0.3)
            w.on_read, w.denied = None, set()
            w.save(a, VOLUME, 0.2)
            case(f"2722 one name, {label}, the copy held against the reading", ("saved", [CUT]), (said, w.copies()))
    for refusals in (1, 50, 10**6):
        with World() as w:
            a = damaged(w)
            w.damage(CUT)
            w.denied, w.on_swap = UNREAD, new_file_refused(w, refusals)
            w.save(a, VOLUME, 0.3)
            case(f"2722 a file no one can read, {refusals} refusals, one name", [CUT], w.copies())
    for label, hook in (("its own swap", "swap"), ("the link", "link"), ("the reading of a copy", "read")):
        for linked in (True, False):
            with World() as w:
                a = damaged(w, NEWER)
                before = w.copies()
                w.damage(CUT)

                def goes(*given):
                    if hook == "swap" and w.probing or hook == "link" or given and "unopened" in given[0]:
                        real["unlink"](w.file, missing_ok=True)
                    if hook == "link" and not linked:
                        raise OSError(22, "no links")

                setattr(w, f"on_{hook}", goes)
                if not linked and hook != "link":
                    w.on_link = lambda: (_ for _ in ()).throw(OSError(22, "no links"))
                said = w.save(a, VOLUME, 0.3)
                w.on_swap = w.on_link = w.on_read = None
                extra = [each for each in w.copies()[len(before):] if each != CUT]
                case(f"2722 gone before {label}, links {linked}", ("saved", 0.3, []), (said, w.start()[0], extra))
    for label, denied, refused in (
        ("held against all to the end", UNREAD, 10**6),
        ("held against all for a while", UNREAD, 20),
        ("held against the swap to the end", set(), 10**6),
    ):
        with World() as w:
            a = damaged(w)
            w.denied, left = set(denied), [refused]

            def swap():
                if left[0]:
                    left[0] -= 1
                    refuse()
                w.denied = set()

            def read(_):
                w.denied = set(denied) if left[0] else set()

            w.on_swap, w.on_read = swap, read
            w.save(a, VOLUME, 0.3)
            w.on_swap = w.on_read = None
            w.denied = set()
            w.save(a, VOLUME, 0.2)
            case(f"2722 the app's own file {label}, no copy", [], w.copies())
    with World() as w:
        a = damaged(w)
        w.on_fsync = full
        w.save(a, VOLUME, 0.3)
        w.damage(CUT)
        w.save(a, VOLUME, 0.3)
        case("2722 a full disk, no copy of a file that stays", [], w.copies())


def no_links_2722() -> None:
    def no_links():
        raise OSError(22, "no links")

    for label, later, want in (("another content", NEWER, [NEWER]), ("the app's own", None, [])):
        with World() as w:
            a = damaged(w)
            own = w.file.read_bytes()
            w.damage(CUT)
            w.on_link = no_links
            w.on_swap = once(lambda: None, once(lambda: (w.damage(later or own), refuse())))
            said = w.save(a, VOLUME, 0.3)
            case(f"2722 no links, changed to {label} at the first swap", ("saved", 0.3, want), (said, w.start()[0], w.copies()))
    with World() as w:
        a = damaged(w)
        w.damage(CUT)
        seen = []
        w.on_link = no_links
        w.on_fsync = lambda _: seen.append((w.file.read_bytes() != CUT, len(w.copies())))
        said = w.save(a, VOLUME, 0.3)
        case("2722 no links, the choice goes first", ("saved", [(False, 0), (True, 0)], [CUT]), (said, seen, w.copies()))
    with World() as w:
        a = damaged(w)
        w.damage(CUT)
        w.on_link = no_links
        w.on_fsync = once(lambda _: None, full)
        said = w.save(a, VOLUME, 0.3)
        left = [*w.file.parent.glob("*.tmp")]
        case("2722 no links and no room for the copy", ("saved", 0.3, [], []), (said, w.start()[0], w.copies(), left))


def second_2722() -> None:
    """What the copies cost in the second of a save: made-up reads of 5 ms, 20 copies."""
    for label, refused in (("all swaps refused", lambda w: refuse), ("the new file refused", new_file_refused)):
        for unread in (False, True):
            with World() as w:
                a = damaged(w, *(b"{%d" % n for n in range(20)))
                w.damage(CUT)
                w.denied = UNREAD if unread else set()
                w.on_swap, w.read_s, w.swap_s, w.reads = refused(w), 0.005, 0.005, []
                w.now = 0.0
                w.save(a, VOLUME, 0.35)
                took = w.now
                again = len([each for each in w.reads if "unopened" in each])
                ends = 1.0 + 20 * 0.005 + 0.03
                case(f"2722 {label}, unread {unread}: each copy read once at most", (True, True), (again <= 20, took <= ends))
                print(f"     {took:.3f} s, {again} reads of copies, {len(w.swaps)} swaps")


def real_cost() -> None:
    """The clock of the machine: a refused save over an unknown file, and one that goes well."""
    for size, number in ((2_000, 0), (2_000, 20), (5_000_000, 20)):
        for label in ("all refused", "new file refused", "not refused"):
            folder, swap = Path(tempfile.mkdtemp(prefix="holds-")), os.replace
            file = folder / "library" / "settings.json"
            file.parent.mkdir()
            file.write_text(json.dumps({"version": 1, "values": {VOLUME: 0.4}}), "utf-8")
            run.opened(folder, SLICES, State())
            for n in range(1, number + 1):
                file.with_name(f"settings.unopened-{n}.json").write_bytes(b"%09d" % n + b"x" * size)
            file.write_bytes(b"%09d" % 0 + b"x" * size)

            def held(source, target):
                if label == "all refused" or label == "new file refused" and str(source) != str(target):
                    refuse()
                return swap(source, target)

            os.replace, began = held, time.perf_counter()
            try:
                run.save_settings(SaveSettings(VOLUME, 0.3), lambda _: None)
            except PermissionError:
                pass
            finally:
                os.replace = swap
            took = time.perf_counter() - began
            print(f"     real clock, {number} copies of {size} bytes, {label}: {took:.4f} s")
            shutil.rmtree(folder)


def real_clock() -> None:
    """A save held the whole time, with the clock and the waits of the machine."""
    for swap_s in (0.0, 0.005):
        folder, swap, tries = Path(tempfile.mkdtemp(prefix="holds-")), os.replace, []

        def held(*_):
            tries.append(time.perf_counter() - began)
            time.sleep(swap_s)
            refuse()

        run.opened(folder, SLICES, State())
        os.replace, began = held, time.perf_counter()
        try:
            run.save_settings(SaveSettings(VOLUME, 0.3), lambda _: None)
        except PermissionError:
            pass
        finally:
            os.replace = swap
        took = time.perf_counter() - began
        print(f"     held, real clock, swaps of {swap_s * 1000:.0f} ms: {took:.3f} s, last try at {tries[-1]:.3f} s, {len(tries)} tries")
        shutil.rmtree(folder)


for group in (costs, real_clock, real_cost, copies_2722, no_links_2722, second_2722, clock_3171, equals_3171, issue_1, issue_2, issue_3, issue_4, waits, replays, notices, sessions):
    group()
bad = [name for name, ok in results if not ok]
print(f"{len(results)} cases, {len(bad)} differ: {bad}")
print("code:", Path(run.__file__).parents[3])
sys.exit(bool(bad))
