import json, os, sys, tempfile, time
from pathlib import Path

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.settings import run

AUTO, LEVEL, VOLUME = "autoplay.on", "mix.auto_level", "mix.volume"
SLICES = (AutoplayState, MixState)
swap, sync, read, temporary = os.replace, os.fsync, Path.read_bytes, tempfile.mkstemp
wrong = []


def refuse():
    raise PermissionError(13, "held by another program")


def full():
    raise OSError(28, "No space left on device")


def steps(*each):
    left = [*each]
    return lambda: left.pop(0)() if left else None


class Disk:
    """A data folder where the time and each refusal are made up."""

    def __init__(self, values, config=None):
        self.now = self.reading = 0.0
        self.swapping = self.syncing = self.sleeping = self.making = lambda: None
        self.unread, self.told = (), []
        self.folder = Path(tempfile.mkdtemp())
        self.file = self.folder / "library/settings.json"
        self.config = self.folder / "library/config.json"
        self.file.parent.mkdir()
        if config:
            self.config.write_text(json.dumps(config))
        self.put(values)
        os.replace = lambda *given: (self.swapping(), swap(*given))
        os.fsync = lambda given: (sync(given), self.syncing())
        tempfile.mkstemp = lambda **given: (self.making(), temporary(**given))[1]
        time.perf_counter = time.monotonic = lambda: self.now
        time.sleep = self.sleep
        Path.read_bytes = lambda path: self.reads(path)
        Path.read_text = lambda path, encoding=None: self.reads(path).decode()

    def sleep(self, seconds):
        self.now += seconds
        self.sleeping()

    def reads(self, path):
        self.now += self.reading
        if path.name in self.unread:
            refuse()
        return read(path)

    def put(self, values):
        self.file.write_text(json.dumps({"version": 1, "values": values}), "utf-8")

    def edit(self, name, value=None):
        values = json.loads(read(self.file))["values"]
        self.put({k: v for k, v in (values | {name: value}).items() if v is not None})

    def session(self):
        run.opened(self.folder, SLICES, State())
        return run.memory[:]

    def save(self, session, name, value):
        outer, run.memory[:] = run.memory[:], session
        try:
            run.save_settings(SaveSettings(name, value), lambda e: self.told.append(e.unsaved))
        except OSError:
            pass
        session[:], run.memory[:] = run.memory, outer

    def starts(self):
        self.unread, outer = (), run.memory[:]
        state, _ = run.opened(self.folder, SLICES, State())
        run.memory[:] = outer
        return state[MixState].volume, state[AutoplayState].on, state[MixState].auto_level


def case(name, want, got):
    print("ok   " if want == got else "WRONG", name, "" if want == got else f"{want=} {got=}")
    wrong.extend([name] * (want != got))


for first, told in (((), [True]), ((0.25,), [True, False])):
    d = Disk({VOLUME: 0.4})
    a = d.session()
    d.put({VOLUME: 0.35})
    d.syncing = full
    for each in first:
        d.save(a, VOLUME, each)
    d.syncing, d.swapping = lambda: None, lambda: (d.put({VOLUME: 0.4}), refuse())
    d.save(a, VOLUME, 0.4 if first else 0.35)
    case(f"1. the notice, 0.4 put back in the file during the tries: {told}", told, d.told)

d = Disk({VOLUME: 0.4})
a = d.session()
d.edit(LEVEL, False)
d.save(a, VOLUME, 0.35)
d.unread = ("settings.json",)
d.save(a, VOLUME, 0.3)
d.swapping = refuse
d.save(a, LEVEL, False)
case("2. the notice of a choice that the last swap took out of the file", [True], d.told)

for name, reading, until in (("reads of 5 ms", 0.005, 0), ("0.6 s of changes", 0, 0.6)):
    d = Disk({VOLUME: 0.4})
    a = d.session()
    d.now, d.reading, d.swapping = -reading, reading, refuse
    d.syncing = steps(lambda: d.edit("mix.new", 1))
    d.sleeping = lambda: d.now < until and d.edit("mix.new", d.now)
    d.save(a, VOLUME, 0.35)
    case(f"3. the wait with {name}, {d.now:.3f} s", True, 0.99 <= round(d.now, 6) <= 1.0)

d = Disk({VOLUME: 0.4})
a = d.session()
d.syncing = steps(lambda: d.edit(LEVEL, False), lambda: (d.edit(LEVEL), refuse()))
d.save(a, VOLUME, 0.35)
case("4. a setting taken out during a refused rewrite", (0.35, True, True), d.starts())

d = Disk({VOLUME: 0.4})
a = d.session()
d.now, d.reading, d.syncing = 0.0, 0.00012, steps(lambda: d.sleep(0.009))
d.swapping = lambda: d.now < 0.995 and refuse()
d.save(a, VOLUME, 0.35)
case("a file held until 0.995 s from the start", 0.35, d.starts()[0])

for later in (True, None):
    for failed in (False, True):
        d = Disk({VOLUME: 0.4})
        a = d.session()
        d.edit(AUTO, False)
        d.save(a, VOLUME, 0.35)
        d.edit(AUTO, later)
        d.syncing = full if failed else d.syncing
        d.save(a, VOLUME, 0.3)
        d.syncing, d.unread = lambda: None, ("settings.json",)
        d.save(a, VOLUME, 0.25)
        d.unread = ()
        d.save(a, VOLUME, 0.2)
        name = f"autoplay off, then {later}, {'full disk, ' if failed else ''}reading refused"
        case(name, (0.2, True), d.starts()[:2])

for name, choices, told in (
    ("off chosen on a full disk", [(AUTO, False)], [True]),
    ("the volume put back on a full disk", [(VOLUME, 0.25), (VOLUME, 0.35)], [True, False]),
):
    d = Disk({VOLUME: 0.4})
    a = d.session()
    d.edit(AUTO, False)
    d.save(a, VOLUME, 0.35)
    d.edit(AUTO, True)
    d.syncing = full
    for choice in choices:
        d.save(a, *choice)
    case(f"the notice, {name}", told, d.told)

for unread in ((), ("config.json",)):
    d = Disk({VOLUME: 0.4}, {"auto": False})
    a = d.session()
    d.making, d.unread = refuse, unread
    d.save(a, AUTO, True)
    d.unread = ("config.json",)
    d.save(a, VOLUME, 0.25)
    d.save(a, VOLUME, 0.4)
    case(f"the notice, off only in config.json, refused at first: {bool(unread)}", [True], d.told)

d = Disk({VOLUME: 0.4}, {"auto": False})
a = d.session()
d.save(d.session(), AUTO, False)
d.config.unlink()
d.making = refuse
d.save(a, VOLUME, 0.25)
d.unread = ("settings.json",)
d.save(a, VOLUME, 0.4)
case("the notice, the volume put back while no one can read", [True, False], d.told)

for on in (True, False):
    for unread in ((), ("settings.json",)):
        d = Disk({VOLUME: 0.4})
        a, b = d.session(), d.session()
        for choice in ((VOLUME, 0.35), (AUTO, False), (AUTO, True)):
            d.save(b, *choice)
        d.making = steps(lambda: d.save(b, AUTO, False))
        d.save(a, VOLUME, 0.35)
        if on:
            d.save(b, AUTO, True)
        d.unread = unread
        d.save(a, VOLUME, 0.25)
        d.unread = ()
        d.save(a, VOLUME, 0.2)
        name = f"two runs, the other saved {on} last"
        name += ", in a file no one can read: written over" if unread else ""
        case(name, (0.2, on or bool(unread)), d.starts()[:2])

print(len(wrong), "wrong, code of", Path(run.__file__).parents[3])
sys.exit(bool(wrong))
