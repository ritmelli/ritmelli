import contextlib, io, json, os, sys, tempfile, time
from contextlib import contextmanager
from pathlib import Path

from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.sound_device import start as sound
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.legacy import folder
from ritmelli.transports import run

SONG, WINDOWS = "dQw4w9WgXcQ", sys.platform == "win32"
NAME, NEW = f"{SONG}.webm", f"{SONG}.m4a"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
ID, LINK = {"youtube_id": SONG}, {"url": "https://downloads.example.com/song.mp3"}
asked, keepers, keeper_of = [], [], run.keeper_of
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "sound", lambda effect, _: asked.append(effect))
fakes[AnalyzeTrack] = Executor(AnalyzeTrack, "sound", lambda *_: None)
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors, sound.start = lambda: fakes, lambda *_: lambda: None


def keeping(*given):
    made = keeper_of(*given)
    keepers.append(made[0])
    return made


run.keeper_of = keeping


@contextmanager
def refused(path, *calls):
    """Another program holds path, so the system refuses each of these calls on it."""
    owners = {"unlink": Path, "open": Path, "replace": os}
    real = {call: getattr(owners[call], call) for call in calls}

    def refusing(call):
        def tried(*args, **given):
            if Path(args[1 if call == "replace" else 0]) == path:
                raise PermissionError(13, "held by another program")
            return real[call](*args, **given)

        return tried

    for call in calls:
        setattr(owners[call], call, refusing(call))
    try:
        yield
    finally:
        for call in calls:
            setattr(owners[call], call, real[call])


@contextmanager
def held(path):
    """Something has the file open. On Windows it is open for real, and that refuses the delete."""
    with open(path, "rb") if WINDOWS else refused(path, "unlink"):
        yield


@contextmanager
def closed_to_the_app(path):
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(0o700)


class App:
    def __init__(self, base):
        self.base, self.here = base, base / "Ritmelli" / "library"
        self.here.mkdir(parents=True)
        self.audio, self.mark = self.here / NAME, self.here / f"{NAME}.deleted"
        self.shelf = self.here / "shelf.json"
        self.audio.write_bytes(b"the song")
        self.write([ROW])

    def write(self, rows):
        self.shelf.write_text(json.dumps({"version": 1, "records": rows, "imported": []}))

    def open(self):
        folder.base = lambda: self.base
        keepers.clear(), asked.clear(), children.stopped.clear()
        self.running = run.served(0)
        self.keeper = keepers[0]

    def close(self):
        self.running.close()

    def start(self):
        self.open(), self.close()

    def until(self, true):
        end = time.monotonic() + 10
        while not true():
            assert time.monotonic() < end, "not in 10 s"
            time.sleep(0.01)

    def now(self, kind):
        return self.keeper.snapshot().state[kind]

    def ask(self, command, **args):
        assert self.keeper.submit(command, args, Role.PC, "").result().error is None

    def play(self):
        self.ask("play_now", youtube_id=SONG)
        self.until(lambda: self.now(PlaybackState).status == "playing")

    def analyze(self):
        self.running.post(AnalysisAsked(self.now(LibraryState).shelf[0]))
        self.until(lambda: self.now(LibraryState).analyzing)

    def deleted(self, how="play"):
        self.open()
        getattr(self, how)()
        self.ask("delete", id=SONG)
        self.until(lambda: SONG not in self.ids())
        return self

    def ids(self):
        """The records of the shelf on the disk, or the one of the song while that is being written."""
        try:
            return [each["id"] for each in json.loads(self.shelf.read_bytes())["records"]]
        except OSError:
            return [SONG]

    def saved(self, **args):
        self.ask("save", **args)
        self.until(lambda: asked)

    def back(self):
        (self.here / NEW).write_bytes(b"new")
        hit = Hit(f"youtube:{SONG}", "One", 180.0, None, None)
        self.running.post(Downloaded(asked[-1], NEW, hit, "2000-01-01"))
        self.until(lambda: self.now(LibraryState).shelf)

    def left(self):
        return sorted(e.name.removeprefix(SONG) for e in self.here.iterdir() if e.suffix != ".json")

    def then(self, starts=1):
        """What is there once the app closed, and after some starts."""
        self.close()
        first = self.left()
        for _ in range(starts):
            self.start()
        return first, self.left()


BOTH, GONE, FILE = [".webm", ".webm.deleted"], [], [".webm"]


def plain(app, how):
    return app.deleted(how).then(), (GONE, GONE)


def asked_again(app, ask):
    app.deleted().saved(**ask)
    return app.then(4), (FILE, FILE)


def asked_before(app):
    app.open()
    app.saved(**LINK)
    app.play()
    app.ask("delete", id=SONG)
    return app.then(), (GONE, GONE)


def with_another_file(app):
    app.deleted().saved(**ID)
    app.back()
    return app.then(), ([".m4a"], [".m4a"])


def shelf_not_saved(app, again):
    app.open()
    app.play()
    with refused(app.shelf, "replace"):
        app.ask("delete", id=SONG)
        time.sleep(1.5)
        if not again:
            app.close()
            first = app.left()
    if again:
        app.ask("volume", level=0.5)
        app.saved(**{"youtube_id": "aBcDeFgHiJk"})
        app.close()
        return (app.left(), None), (GONE, None)
    app.open()
    shown = [each.id for each in app.now(LibraryState).shelf]
    app.close()
    return (first, app.left(), shown), (BOTH, FILE, [SONG])


def file_held(app):
    app.deleted()
    with held(app.audio):
        app.close()
    first = app.left()
    app.start()
    return (first, app.left()), (BOTH, GONE)


def mark_unread(app):
    app.deleted()
    with refused(app.mark, "open"):
        app.close()
    first = app.left()
    app.start()
    return (first, app.left()), (BOTH, GONE)


def no_access(app):
    app.deleted()
    with closed_to_the_app(app.here):
        app.close()
    first = app.left()
    app.start()
    return (first, app.left()), (BOTH, GONE)


def another_file_over(app):
    app.deleted()
    app.audio.write_bytes(b"a file of the person")
    os.utime(app.audio, (1e9, 1e9))
    return app.then(4), (FILE, FILE)


def old_library(app, text, wanted):
    (app.here / "library.json").write_text(text)
    return app.deleted().then(), wanted


def two_records(app):
    app.write([ROW, ROW | {"id": "twin", "youtube_id": None}])
    return app.deleted().then(4), (FILE, FILE)


OLD_ROWS = json.dumps([{"id": "old", "title": "Old", "added": "2000", "file": NAME}])
cases = [
    ("deleted while it plays: no file once the app closed", plain, "play"),
    ("deleted under analysis: no file once the app closed", plain, "analyze"),
    ("saved again by id after the delete: the file stays", asked_again, ID),
    ("saved again by a link that gives no id: the file stays", asked_again, LINK),
    ("another download asked for before the delete: no file", asked_before),
    ("saved again and back with another file: only that one", with_another_file),
    ("the disk saved no shelf since the delete: the next start shows the song again, with its file", shelf_not_saved, False),
    ("the disk saved the shelf later: no file", shelf_not_saved, True),
    ("the file is open in another program: the app closes, and the next start deletes it", file_held),
    ("its .deleted file cannot be read: the same", mark_unread),
    ("another file put over it: that one stays", another_file_over),
    ("library.json lists the file: it stays", old_library, OLD_ROWS, (FILE, FILE)),
    ("library.json does not open: the file stays", old_library, "[", (BOTH, BOTH)),
    ("another record has the same file: it stays", two_records),
]
if not WINDOWS:
    cases += [("no access to the folder: the app closes, and the next start deletes the file", no_access)]
wrong = 0
for said, case, *given in cases:
    with tempfile.TemporaryDirectory() as made, contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        got, wanted = case(App(Path(made)), *given)
    wrong += got != wanted
    print("PASS" if got == wanted else f"FAIL {got}", said)
print(f"{len(cases)} cases, {wrong} failed")
sys.exit(wrong > 0)
