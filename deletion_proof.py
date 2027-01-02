import hashlib, json, os, subprocess, sys, tempfile, time, wave
from contextlib import suppress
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
MARK = f"{NAME}.deleted"
ROW = {"id": SONG, "title": "One", "added": "2000", "youtube_id": SONG, "file": NAME}
OLD_DATE = 10**18
IN_2001 = 981173106 * 10**9
ASKS = {"id": {"youtube_id": SONG}, "link": {"url": "https://downloads.example.com/song.mp3"}}
SHARES = {
    3: "opened like Python and most programs do: others read it, none deletes it",
    0: "opened with no sharing: others neither read nor delete it",
}
HOLDER = """
import ctypes, sys
create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
create.restype = ctypes.c_void_p
create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                   ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
handle = create(sys.argv[1], 0x80000000, int(sys.argv[2]), None, 3, 0x80, None)
print("failed" if handle in (None, ctypes.c_void_p(-1).value) else "holds", flush=True)
sys.stdin.read()
"""
fakes = executors("mock", EFFECT_PACKAGES) | executors("run", ("ritmelli.storage",))
fakes[DownloadAudio] = Executor(DownloadAudio, "sound", lambda *_: None)
children.warm = run.pedal_of = lambda *_: None
run.mixed_executors = lambda: fakes


class Holder:
    """Another process that holds a file open."""

    def __init__(self, path, share):
        argv = [sys.executable, "-c", HOLDER, str(path), str(share)]
        self.child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.child.stdout.readline().strip() == "holds"

    def still(self):
        assert self.child.poll() is None
        return True

    def end(self):
        self.child.stdin.close()
        self.child.wait()


def opened(folder):
    keeper, _ = run.keeper_of(REGISTRY, folder)
    run.post_downloads_left(keeper)
    keeper.start()
    return keeper


def ask(keeper, command, **args):
    error = keeper.submit(command, args, Role.PC, "").result().error
    assert error is None, error


def there(here):
    return sorted(e.name for e in here.iterdir() if e.name != "shelf.json")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reads(ffmpeg):
    alive = ffmpeg._child.wait(0) is None
    assert alive, "ffmpeg ended too soon"
    return alive


def refusal(do):
    try:
        do()
    except PermissionError as error:
        return f"refused, winerror {error.winerror}" if error.winerror else f"refused, errno {error.errno}"
    return "works"


def library(folder):
    here = folder / "library"
    here.mkdir()
    audio = here / NAME
    with wave.open(str(audio), "wb") as sound:
        sound.setparams((2, 2, 48000, 0, "NONE", ""))
        sound.writeframes(os.urandom(4 * 48000 * 120))
    os.utime(audio, ns=(OLD_DATE, OLD_DATE))
    (here / "shelf.json").write_text(json.dumps({"version": 1, "records": [ROW], "imported": []}))
    return here, audio, here / MARK


def deleted(folder, how):
    keeper = opened(folder)
    if how == "analyzing":
        rev, state = keeper.snapshot()
        keeper._now = Snapshot(rev, state.put(replace(state[LibraryState], analyzing=SONG)))
    else:
        ask(keeper, "play_now", youtube_id=SONG)
        while keeper.snapshot().state[PlaybackState].status != "playing":
            time.sleep(0.01)
    ask(keeper, "delete", id=SONG)
    while not saved(folder / "library" / "shelf.json"):
        time.sleep(0.01)
    return keeper


def saved(shelf):
    """The disk has the shelf without the song."""
    with suppress(OSError):
        return SONG not in shelf.read_text()


def ffmpeg_reads(audio):
    ffmpeg = decoder(Path(sys.argv[1]).resolve())(str(audio), 0.0)
    assert ffmpeg.read(4800) is not None
    return ffmpeg


def the_defect(folder, how):
    here, audio, mark = library(folder)
    ffmpeg = ffmpeg_reads(audio)
    try:
        deleted(folder, how).stop()
        date = audio.stat().st_mtime_ns
        print(f"{how}: deleted while ffmpeg reads ({reads(ffmpeg)}), app closed: {there(here)}")
        print(f"  date before {OLD_DATE}, now {date}, in the .deleted file {json.loads(mark.read_bytes())}")
        assert date != OLD_DATE and json.loads(mark.read_bytes()) == {"deleted": date}
        keeper = opened(folder)
        shelf = keeper.snapshot().state[LibraryState].shelf
        keeper.stop()
        print(f"  a start with ffmpeg reading ({reads(ffmpeg)}): {there(here)}, shelf {shelf}")
        assert there(here) == [NAME, MARK] and shelf == ()
        print(f"  a delete of the audio by hand: {refusal(audio.unlink)}")
        assert there(here) == [NAME, MARK]
        reads(ffmpeg)
    finally:
        ffmpeg.close()
    opened(folder).stop()
    print(f"  the start after ffmpeg ended: {there(here)}")
    assert there(here) == []


def the_held_marker(folder, by, share):
    here, audio, mark = library(folder)
    first = sha(audio)
    ffmpeg = ffmpeg_reads(audio)
    holder = None
    try:
        keeper = deleted(folder, "playing")
        noted = json.loads(mark.read_bytes())
        holder = Holder(mark, share)
        print(f"saved again by {by}, .deleted held by another process, {SHARES[share]}")
        read, unlink = refusal(mark.read_bytes), refusal(mark.unlink)
        print(f"  by hand, to read .deleted: {read}; to delete it: {unlink}")
        assert unlink == "refused, winerror 32" and read.startswith("works" if share else "refused")
        ask(keeper, "save", **ASKS[by])
        keeper.stop()
        date = audio.stat().st_mtime_ns
        rows = json.loads((here / "shelf.json").read_bytes())["downloads"]
        print(f"  ffmpeg reads ({reads(ffmpeg)}), held ({holder.still()}), app closed: {there(here)}")
        print(f"  date of the audio {date}, in .deleted {noted}, starts of the request {[row['starts'] for row in rows]}")
        assert there(here) == [NAME, MARK] and date == IN_2001 != noted["deleted"]
        opened(folder).stop()
        print(f"  a start with ffmpeg reading ({reads(ffmpeg)}) and .deleted held ({holder.still()}): {there(here)}")
        ffmpeg.close()
        for _ in range(4):
            opened(folder).stop()
        print(f"  4 starts after ffmpeg ended, .deleted held ({holder.still()}): {there(here)}")
        assert there(here) == [NAME, MARK] and sha(audio) == first
    finally:
        ffmpeg.close()
        if holder:
            holder.end()
    for count in (1, 2):
        opened(folder).stop()
        print(f"  start {count} after the other process ended: {there(here)}, the same bytes: {sha(audio) == first}")
        assert there(here) == [NAME] and sha(audio) == first


stories = [(the_defect, how) for how in ("playing", "analyzing")]
stories += [(the_held_marker, by, share) for by in ASKS for share in SHARES]
for story, *given in stories:
    with tempfile.TemporaryDirectory() as made:
        story(Path(made), *given)
print("PASS")
