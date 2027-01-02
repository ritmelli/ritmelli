import json, os, sys, tempfile, time
from pathlib import Path

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Role
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack, TrackAnalyzed
from ritmelli.sources import children
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.start_test import REGISTRY
from ritmelli.transports import run

SONG = "dQw4w9WgXcQ"
OLD, NEW = f"{SONG}.webm", f"{SONG}.m4a"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": OLD}
HIT = Hit(f"youtube:{SONG}", "One", 180.0, None, None)
asked, analyses = [], []
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "storage", lambda effect, _: asked.append(effect))
fakes[AnalyzeTrack] = Executor(AnalyzeTrack, "sound", lambda *given: analyses.append(given))
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: fakes


class App:
    def __init__(self, folder):
        self.folder, self.here = folder, folder / "library"
        asked.clear(), analyses.clear()
        self.here.mkdir()
        (self.here / OLD).write_bytes(b"old")
        (self.here / "shelf.json").write_text(json.dumps({"version": 1, "records": [ROW], "imported": []}))
        self.open()

    def open(self):
        self.keeper, *_ = run.keeper_of(REGISTRY, self.folder)
        run.post_downloads_left(self.keeper)
        self.keeper.start()

    def state(self, kind):
        return self.keeper.snapshot().state[kind]

    def ask(self, command, **args):
        assert self.keeper.submit(command, args, Role.PC, "").result().error is None

    def until(self, true):
        end = time.monotonic() + 20
        while not true():
            assert time.monotonic() < end, "not in 20 s"
            time.sleep(0.01)

    def play(self):
        self.ask("play_now", youtube_id=SONG)
        self.until(lambda: self.state(PlaybackState).status == "playing")

    def analyze(self):
        self.keeper.post(AnalysisAsked(self.state(LibraryState).shelf[0]))
        self.until(lambda: analyses)

    def analyzed(self):
        of, emit = analyses.pop()
        emit(TrackAnalyzed(of, -9.0, 100.0, 100.0))

    def analysis_fails(self):
        of, emit = analyses.pop()
        emit(AnalysisFailed(of, "broken"))

    def delete(self):
        self.ask("delete", id=SONG)

    def save(self):
        asked.clear()
        self.ask("save", youtube_id=SONG)
        self.until(lambda: asked)

    def save_by_mirror(self):
        asked.clear()
        self.ask("save", url=f"https://yewtu.be/watch?v={SONG}")
        self.until(lambda: asked)

    def save_by_link_with_the_deletion_held(self):
        unlink = Path.unlink

        def held(path, **given):
            if path.suffix == ".deleted":
                raise PermissionError(13, "held by another program")
            return unlink(path, **given)

        Path.unlink = held
        try:
            asked.clear()
            self.ask("save", url="https://downloads.example.com/song.mp3")
            self.until(lambda: asked)
        finally:
            Path.unlink = unlink

    def back(self):
        self.until(lambda: asked)
        (self.here / NEW).write_bytes(b"new")
        self.keeper.post(Downloaded(asked[-1], NEW, HIT, "2000-01-01"))
        self.until(lambda: self.state(LibraryState).shelf)

    def let_go(self):
        self.keeper.post(FileReleased(str(self.here / OLD)))

    def put_over(self):
        (self.here / OLD).write_bytes(b"a file of the person")
        os.utime(self.here / OLD, (1e9, 1e9))

    def back_unsaved(self):
        swap = os.replace

        def refused(a, b, **given):
            if Path(b).name == "shelf.json":
                raise PermissionError(13, "held by another program")
            return swap(a, b, **given)

        os.replace = refused
        try:
            self.back()
            self.close()
        finally:
            os.replace = swap
        self.open()

    def close(self):
        self.keeper.stop()

    def start(self):
        self.close(), self.open()

    def start_without_the_new_one(self):
        self.close(), (self.here / NEW).unlink(), self.open()

    def files(self):
        return {each.name for each in self.here.iterdir() if each.suffix in (".webm", ".m4a", ".deleted")}


CASES = {
    "1, on the deck, deleted again before the deck lets go: none is left": ("play delete save back delete let_go", set()),
    "2, under analysis, which ends: only the new one": ("analyze delete save back analyzed", {NEW}),
    "2, under analysis, which fails: only the new one": ("analyze delete save back analysis_fails", {NEW}),
    "2, under analysis on the deck, which lets go last: only the new one": ("play analyze delete save back analyzed let_go", {NEW}),
    "2, deleted again before the analysis ends: none is left": ("analyze delete save back delete analyzed", set()),
    "2, the same on the deck, which lets go last: none is left": ("play analyze delete save back delete analyzed let_go", set()),
    "3, closed before the deck lets go: only the new one": ("play delete save back start", {NEW}),
    "3, the same, saved by the link of a mirror: only the new one": ("play delete save_by_mirror back start", {NEW}),
    "3, closed before the analysis ends: only the new one": ("analyze delete save back start", {NEW}),
    "3, closed before the deck lets go, and the new one is lost: none is left": ("play delete save back start_without_the_new_one", set()),
    "the new one plays too as it is deleted: it waits for the deck": ("play delete save back play delete let_go", {NEW, f"{NEW}.deleted"}),
    "the deck lets go before the download ends: the first one goes": ("play delete save let_go", set()),
    "the download has not ended: the first one stays": ("play delete save start", {OLD}),
    "another song saved by a link, with the .deleted file held: the first one goes": ("play delete save back save_by_link_with_the_deletion_held let_go", {NEW}),
    "the disk refuses the shelf with the new one: the first one stays": ("analyze delete save back_unsaved", {OLD, NEW}),
    "a file of the person put over the first one stays": ("play delete save put_over back let_go start", {OLD, NEW}),
    "limit, closed before the download ends, which ends in the next run: the first one stays": ("play delete save start back start", {OLD, NEW}),
}
wrong = 0
for said, (steps, wanted) in CASES.items():
    with tempfile.TemporaryDirectory() as made:
        app = App(Path(made))
        for step in steps.split():
            getattr(app, step)()
        app.close()
        got = app.files()
    wrong += got != wanted
    print("PASS" if got == wanted else f"FAIL {sorted(got)}", said)
print(f"{len(CASES)} cases, {wrong} failed")
sys.exit(wrong > 0)
