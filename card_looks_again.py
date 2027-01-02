import ctypes, json, os, subprocess, sys, tempfile, time, zlib
from contextlib import contextmanager, redirect_stderr, suppress
from io import StringIO
from pathlib import Path

from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage import start
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run

SONG, WINDOWS = "dQw4w9WgXcQ", sys.platform == "win32"
NAME, EVERYONE = f"{SONG}.webm", "*S-1-1-0"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
ID, LINK = {"youtube_id": SONG}, {"url": "https://downloads.example.com/song.mp3"}
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "sound", lambda *_: None)
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: fakes
if WINDOWS:  # with SeBackupPrivilege (17) and SeRestorePrivilege (18), an administrator lists a denied folder: 4 removes each
    token, api = ctypes.c_void_p(), ctypes.windll.advapi32
    api.OpenProcessToken(ctypes.c_void_p(-1), 0x28, ctypes.byref(token))
    api.AdjustTokenPrivileges(token, 0, (ctypes.c_uint32 * 7)(2, 17, 0, 4, 18, 0, 4), 0, None, None)


def acl(folder, *args):
    subprocess.run(["icacls", str(folder), *args], check=True, stdout=subprocess.DEVNULL)


@contextmanager
def denied(folder, mode):
    """The system refuses the folder, with real permissions, and gives it back. With nothing refused, the case fails."""
    rights = "(OI)(CI)(RD,X,RA,REA)" if mode == 0 else "(RD)"
    try:
        acl(folder, "/deny", f"{EVERYONE}:{rights}") if WINDOWS else folder.chmod(mode)
        with suppress(PermissionError):
            print("     nothing refused, the folder lists", os.listdir(folder))
            raise OSError
        yield
        with suppress(PermissionError):
            print("     at the end nothing refused, the folder lists", os.listdir(folder))
            raise OSError
        print("     still refused at the end")
    finally:
        acl(folder, "/remove:d", EVERYONE) if WINDOWS else folder.chmod(0o700)


class App:
    def __init__(self, folder):
        self.folder, self.other = folder / "data", folder / "other"
        self.here = self.other / "library"
        self.here.mkdir(parents=True)
        self.folder.mkdir()
        if WINDOWS:
            import _winapi

            _winapi.CreateJunction(str(self.here), str(self.folder / "library"))
        else:
            (self.folder / "library").symlink_to(self.here)
        self.audio, self.shelf = self.here / NAME, self.here / "shelf.json"
        self.audio.write_bytes(b"the song")
        self.shelf.write_text(json.dumps({"version": 1, "records": [ROW], "imported": []}))

    def open(self):
        self.keeper, *_ = run.keeper_of(REGISTRY, self.folder)
        run.post_downloads_left(self.keeper)
        self.keeper.start()

    def starts(self, count=1):
        for _ in range(count):
            self.open()
            self.keeper.stop()

    def ask(self, command, **args):
        assert self.keeper.submit(command, args, Role.PC, "").result().error is None

    def delete(self):
        self.ask("play_now", youtube_id=SONG)
        while self.keeper.snapshot().state[PlaybackState].status != "playing":
            time.sleep(0.01)
        self.ask("delete", id=SONG)
        while True:
            with suppress(OSError):
                if not json.loads(self.shelf.read_text())["records"]:
                    return
            time.sleep(0.01)

    def left(self):
        return sorted(e.name for e in self.here.iterdir() if e.suffix != ".json")


def start_with_no_access(app, deleted):
    if deleted:
        app.open()
        app.delete()
        app.keeper.stop()
    kept = app.left()
    with denied(app.other, 0):
        try:
            look = f"answers {(app.folder / 'library').is_dir()}"
        except OSError as error:
            look = f"raises {type(error).__name__}"
        notes = start.load((), app.folder).notes
        app.starts()
    text = "\n".join(notes).replace(str(app.folder.parent), "")
    print(f"     is_dir() of the folder {look}, {len(notes)} notes at that start, CRC {zlib.crc32(text.encode()):08x}")
    same = app.left() == kept
    app.starts()
    told = any(note.startswith("library/shelf.json does not open") for note in notes)
    return look == "raises PermissionError" and same and told and app.left() == ([] if deleted else [NAME])


def save_with_no_list(app, ask, earlier):
    app.open()
    if earlier:
        app.delete()
        app.keeper.stop()
    with denied(app.here, 0o300):
        if earlier:
            app.open()
        else:
            app.delete()
        app.ask("save", **ask)
        app.keeper.stop()
    asked = json.loads(app.shelf.read_text())["downloads"]
    print("     on disk:", *(f"{row['ref']} starts={row['starts']}" for row in asked))
    app.starts(4)
    return app.left() == [NAME]


def older_request(app, ask):
    with denied(app.here, 0o300):
        app.open()
        app.ask("save", **ask)
        app.delete()
        app.keeper.stop()
    app.starts()
    return app.left() == []


cases = [
    ("1. no access to the folder of the library, nothing deleted: the app opens, with its notes", start_with_no_access, False),
    ("1. no access, a deletion left: the app opens, and the next start ends the deletion", start_with_no_access, True),
    ("2. no listing, deleted, saved again by id, closed: the file is there after 4 starts", save_with_no_list, ID, False),
    ("2. the same, by a link that gives no id", save_with_no_list, LINK, False),
    ("2. the same by id, the song deleted in an earlier run", save_with_no_list, ID, True),
    ("2. no listing, a request from before the delete: the next start ends the deletion", older_request, LINK),
]
wrong = 0
for said, case, *given in cases:
    with tempfile.TemporaryDirectory() as made, redirect_stderr(StringIO()):
        try:
            good = case(App(Path(made)), *given)
        except OSError as error:
            good = print(f"     {type(error).__name__} came out")
    wrong += not good
    print("PASS" if good else "FAIL", said)
print(f"{len(cases)} cases, {wrong} failed")
sys.exit(wrong > 0)
