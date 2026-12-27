"""A measure on Windows, on a scratch branch that is closed with no merge."""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

FILES = {
    'windows.py': r'''"""On Windows, from the root of a clone: python windows.py <base> <head>, two commits. It runs
orders.py on both trees with the ffmpeg.exe the app ships, and the tests of the shelf storage."""
import hashlib
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

FFMPEG = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"


def run(*args):
    done = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"{done.stdout}{done.stderr[-3000:]}exit {done.returncode}", flush=True)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    place = Path(made)
    print(sys.platform, sys.version, flush=True)
    for name, commit in zip(("base", "head"), sys.argv[1:]):
        subprocess.run(["git", "archive", "--format=zip", "-o", str(place / f"{name}.zip"), commit, "src"], check=True)
        zipfile.ZipFile(place / f"{name}.zip").extractall(place / name)
    ffmpeg = place / "ffmpeg.exe"
    ffmpeg.write_bytes(urllib.request.urlopen(FFMPEG, timeout=60).read())
    assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA
    run(Path(__file__).with_name("orders.py"), ffmpeg, place / "base", place / "head")
    run("-m", "pytest", "-q", "-p", "no:cacheprovider", "src/ritmelli/storage/shelf")
''',
    'orders.py': r'''"""A song that downloads again under another file name: python orders.py <ffmpeg> <tree>...
Each tree runs its own storage, effect by effect, and its own deck, the real ffmpeg. A case
passes when FindAudio gives a whole file after each download and the folder holds the files
the case says. It runs on Linux and on Windows."""
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

WINDOWS = sys.platform == "win32"
HOLDS = "import sys; f = open(sys.argv[1], 'rb'); print(1, flush=True); sys.stdin.read()"


def sound(path):
    """Long enough for ffmpeg to wait for its reader with the file open."""
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, 48000, 0, "NONE", None))
        out.writeframes(path.name.encode().ljust(64)[:64] * 60000)


def cases(ffmpeg, tree):
    from ritmelli.features.library.state import Record
    from ritmelli.kernel import State
    from ritmelli.kernel.effect import executors
    from ritmelli.ports.ffmpeg.run import decoder
    from ritmelli.storage.effects import AudioFile, AudioFound, AudioReleased, DeleteAudio, FindAudio, SaveShelf
    from ritmelli.storage.shelf.run import opened

    storage = executors("run", ("ritmelli.storage",))
    song = Record("song", "Song", None, None, None, None, "2000")
    verdicts = []

    def run(effect):
        events = []
        storage[type(effect)].run(effect, events.append)
        return events

    def downloaded(here, name):
        """The download is whole in the folder before the shelf hears of it."""
        sound(here / name)
        return SaveShelf((song,), (AudioFile("song", name),))

    def found():
        [said] = run(FindAudio("song"))
        if not isinstance(said, AudioFound):
            return "missing"
        path = Path(said.stream)
        return path.name if path.stat().st_size == 3840044 else "cut"

    def case(name, steps, plays, files):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
            opened(Path(made), State())
            here = Path(made) / "library"
            here.mkdir(exist_ok=True)
            try:
                heard = steps(here)
            except Exception as error:
                heard = [f"{type(error).__name__}: {error}".replace(str(here), "<folder>")]
            there = sorted(each.name for each in here.iterdir() if each.name != "shelf.json")
        right = (heard, there) == (plays, files)
        verdicts.append(right)
        print(f"{'PASS' if right else 'FAIL'} {tree[:7]}, {name}: plays {heard}, folder {there}", flush=True)

    def again(release_first):
        def steps(here):
            run(downloaded(here, "song.1.wav"))
            deck = decoder(ffmpeg)(str(here / "song.1.wav"), 0.0)
            assert deck.read(1000) is not None
            run(SaveShelf(()))
            run(DeleteAudio("song", in_use=True))
            save = downloaded(here, "song.2.wav")
            for released in (release_first, not release_first):
                if released:
                    deck.close()
                    run(AudioReleased(str(here / "song.1.wav")))
                else:
                    run(save)
            heard = [found()]
            run(downloaded(here, "song.3.wav"))
            return [*heard, found()]

        return steps

    def on_the_deck(here):
        run(downloaded(here, "song.1.wav"))
        deck = decoder(ffmpeg)(str(here / "song.1.wav"), 0.0)
        assert deck.read(1000) is not None
        run(downloaded(here, "song.2.wav"))
        assert deck.read(1000) is not None
        deck.close()
        return [found()]

    def gone(here):
        run(downloaded(here, "song.1.wav"))
        (here / "song.1.wav").unlink()
        run(downloaded(here, "song.2.wav"))
        return [found()]

    def held(here):
        run(downloaded(here, "song.1.wav"))
        save = downloaded(here, "song.2.wav")
        other = subprocess.Popen([sys.executable, "-c", HOLDS, str(here / "song.2.wav")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        other.stdout.readline()
        try:
            run(save)
        finally:
            other.communicate()
        heard = [found()]
        run(downloaded(here, "song.3.wav"))
        return [*heard, found()]

    def measured(here):
        """The app sends no DeleteAudio while the analysis reads the file, nor once the song is back."""
        run(downloaded(here, "song.1.wav"))
        run(SaveShelf(()))
        run(downloaded(here, "song.2.wav"))
        return [found()]

    def in_capitals(here):
        run(downloaded(here, "song.1.wav"))
        run(downloaded(here, "SONG.1.WAV"))
        return [found()]

    one, two = "song.1.wav", "song.2.wav"
    case("deleted on the deck, let go and then saved again", again(True), [two, two], [two])
    case("deleted on the deck, saved again and then let go", again(False), [two, two], [two])
    case("downloaded again while the deck plays it", on_the_deck, [one], [one])
    case("downloaded again once its file is gone", gone, [two], [two])
    case("downloaded again, and a program holds the copy", held, [one, one], [one, two] if WINDOWS else [one])
    case("downloaded again with its name in capitals", in_capitals, [one], [one] if WINDOWS else ["SONG.1.WAV", one])
    case("deleted under analysis and saved again, and the old file stays", measured, [two], [one, two])
    print(f"{sum(verdicts)} of {len(verdicts)} pass", flush=True)


if sys.argv[1] == "--in":
    cases(Path(sys.argv[2]), sys.argv[3])
else:
    for tree in sys.argv[2:]:
        env = os.environ | {"PYTHONPATH": str(Path(tree).resolve() / "src")}
        subprocess.run([sys.executable, __file__, "--in", sys.argv[1], Path(tree).name], env=env, check=True)
''',
    'probe.py': r'''"""python probe.py <ffmpeg> <tree>...: what the system answers while the deck or another program
holds a file of the library, and names that differ only in capitals. The storage and the deck
are the ones of each tree."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

WINDOWS = sys.platform == "win32"
HOLDS = "import sys; f = open(sys.argv[1], 'rb'); print(1, flush=True); sys.stdin.read()"
FRAMES = 960000


def sound(path):
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, 48000, 0, "NONE", None))
        out.writeframes(path.name.encode().ljust(64)[:64] * 60000)


def refusal(path):
    """Asks the system to delete the file, and says its answer."""
    try:
        path.unlink()
    except OSError as error:
        return f"{type(error).__name__} WinError {getattr(error, 'winerror', None)}: {error.strerror}"
    return "deleted"


def cases(ffmpeg, tree):
    import ritmelli.storage.shelf.run as code
    from ritmelli.features.library.state import Record
    from ritmelli.kernel import State
    from ritmelli.kernel.effect import executors
    from ritmelli.ports.ffmpeg.run import decoder
    from ritmelli.storage.effects import AudioFile, AudioFound, FindAudio, SaveShelf

    storage = executors("run", ("ritmelli.storage",))
    song = Record("song", "Song", None, None, None, None, "2000")
    other = Record("other", "Other", None, None, None, None, "2000")
    verdicts = []
    print(f"\n== {tree}, the code of {Path(code.__file__).relative_to(Path(sys.argv[4]))}", flush=True)

    def run(effect):
        events = []
        storage[type(effect)].run(effect, events.append)
        return events

    def save(here, name, record=song, shelf=(song,)):
        """The download is whole in the folder, and then the shelf hears of it."""
        try:
            run(SaveShelf(shelf, (AudioFile(record.id, name),)))
        except Exception as error:
            return f"FAILED {type(error).__name__}: {error}".replace(str(here), "<folder>")
        return "no error"

    def plays(record="song"):
        [said] = run(FindAudio(record))
        return Path(said.stream).name if isinstance(said, AudioFound) else "missing"

    def folder(here):
        return sorted(e.name for e in here.iterdir() if e.suffix != ".json")

    def new(made, old=()):
        here = Path(made) / "library"
        here.mkdir()
        if old:
            (here / "library.json").write_text(json.dumps(list(old)), "utf-8")
        code.opened(Path(made), State())
        return here

    def judge(case, right, *said):
        verdicts.append(right)
        print(f"{'PASS' if right else 'FAIL'} {tree}, {case}", *(f"     {each}" for each in said), sep="\n", flush=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        here = new(made)
        one, two = here / "song.1.wav", here / "song.2.wav"
        sound(one)
        first = save(here, one.name)
        deck = decoder(ffmpeg)(str(one), 0.0)
        heard = len(deck.read(1000))
        before = refusal(one) if WINDOWS else "not asked"
        sound(two)
        again = save(here, two.name)
        after = refusal(one) if WINDOWS else "not asked"
        while (block := deck.read(48000)) is not None:
            heard += len(block)
        deck.close()
        there = folder(here)
        judge(
            "the deck holds the file of the song while it downloads again",
            (first, again, plays(), there, heard) == ("no error", "no error", one.name, [one.name], FRAMES)
            and (not WINDOWS or "WinError 32" in before and "WinError 32" in after),
            f"delete {one.name} with the deck on it, before the save: {before}",
            f"the save of {two.name}: {again}",
            f"delete {one.name} with the deck on it, after the save: {after}",
            f"the deck gave {heard} of {FRAMES} frames, the song plays {plays()}, folder {there}",
        )

    for held in ("by another program", "by the read-only mark"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
            here = new(made)
            one, two = here / "song.1.wav", here / "song.2.wav"
            sound(one)
            save(here, one.name)
            sound(two)
            if held == "by another program":
                program = subprocess.Popen([sys.executable, "-c", HOLDS, str(two)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                program.stdout.readline()
            else:
                two.chmod(stat.S_IREAD)
            asked = refusal(two) if WINDOWS else "not asked"
            again = save(here, two.name)
            there, played = folder(here), plays()
            if held == "by another program":
                program.communicate()
            else:
                for each in here.iterdir():
                    each.chmod(stat.S_IREAD | stat.S_IWRITE)
            kept = [one.name, two.name] if WINDOWS else [one.name]
            judge(
                f"the new copy is held {held}",
                (again, played, there) == ("no error", one.name, kept) and (not WINDOWS or "PermissionError" in asked),
                f"delete {two.name}, asked before the save: {asked}",
                f"the save of {two.name}: {again}",
                f"the song plays {played}, folder {there}",
            )

    for whose, small, big in (
        ("the song itself", "song.1.wav", "SONG.1.WAV"),
        ("the song itself, with accents", "\u00e1gua \u00e7.wav", "\u00c1GUA \u00c7.WAV"),
        ("another song on the shelf", "other.wav", "OTHER.WAV"),
        ("a song of v0.7.0", "old.wav", "OLD.WAV"),
    ):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
            here = new(made, [{"id": "old", "title": "Old", "added": "2000", "file": small}] if "v0.7.0" in whose else ())
            sound(here / small)
            shelf = (song,)
            if whose == "another song on the shelf":
                shelf = (song, other)
                save(here, small, other, (other,))
            if "itself" not in whose:
                sound(here / "song.1.wav")
                save(here, "song.1.wav", song, shelf)
            else:
                save(here, small, song, shelf)
            sound(here / big)
            again = save(here, big, song, shelf)
            played = [plays(), *(["other: " + plays("other")] if other in shelf else [])]
            there = folder(here)
            alike = [name for name in there if name.lower() == small.lower()]
            judge(
                f"the new name differs only in capitals from the one of {whose}",
                again == "no error" and len(alike) == (1 if WINDOWS else 2) and not any("missing" in each for each in played),
                f"the save of {big!a}, with {small!a} in the folder: {again}",
                f"plays {ascii(played)}, folder {ascii(there)}",
            )
    print(f"{sum(verdicts)} of {len(verdicts)} pass", flush=True)


if sys.argv[1] == "--in":
    cases(Path(sys.argv[2]), sys.argv[3])
else:
    for tree in map(Path, sys.argv[2:]):
        env = os.environ | {"PYTHONPATH": str(tree.resolve() / "src")}
        subprocess.run([sys.executable, __file__, "--in", sys.argv[1], tree.name, str(tree.resolve())], env=env, check=True)
''',
}
BASE = "a8ff3260da2a1b9a10eb90ee495917b9a6f4b161"
MAIN = "9e3cfc362da833707dfc4baec0acedc6ff681f66"
HEAD = "bdedc14c06b44ed9702ce6612a09622c82d510f9"
WINDOWS = sys.platform == "win32"


def ffmpeg_of(kit: Path) -> Path:
    if not WINDOWS:
        return Path(str(shutil.which("ffmpeg")))
    text = (kit / "windows.py").read_text("utf-8")
    named = {}
    exec("\n".join(each for each in text.splitlines() if each.startswith(("FFMPEG", "SHA"))), named)
    import hashlib
    import urllib.request

    path = kit / "ffmpeg.exe"
    path.write_bytes(urllib.request.urlopen(named["FFMPEG"], timeout=60).read())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == named["SHA"]
    return path


@pytest.mark.skipif(os.environ.get("GITHUB_JOB") != "pytest", reason="only the Windows pytest job measures")
@pytest.mark.timeout(300)
def test_measure(tmp_path: Path, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONUTF8", "1")
    kit, clone = tmp_path / "kit", tmp_path / "clone"
    kit.mkdir()
    for name, text in FILES.items():
        (kit / name).write_text(text, "utf-8", newline="\n")

    def run(title: str, *args: object, cwd: Path | None = None) -> str:
        done = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        said = done.stdout.replace(str(tmp_path), "<folder>").rstrip()
        with capfd.disabled():
            print(f"\n##### {title}\n{said}\n##### exit {done.returncode}", flush=True)
        return done.stdout

    if WINDOWS:
        subprocess.run(["git", "fetch", "--quiet", "--depth=1", "origin", BASE, MAIN, HEAD], check=True)
    subprocess.run(["git", "worktree", "add", "--quiet", "--detach", str(clone), HEAD], check=True)
    try:
        monkeypatch.setenv("PYTHONPATH", str(clone / "src"))
        run("the checkout under test", "-c", "import subprocess, ritmelli.storage.shelf.run as r; print(r.__file__); print(subprocess.check_output(['git', 'log', '-1', '--format=%H %s'], text=True), subprocess.check_output(['git', 'status', '--short'], text=True))", cwd=clone)
        card = run(f"item 4 of the card: python windows.py {BASE} {HEAD}", kit / "windows.py", BASE, HEAD, cwd=clone)
        names = run("the tests of the shelf on the head, by name", "-m", "pytest", "-v", "-p", "no:cacheprovider", "src/ritmelli/storage/shelf", cwd=clone)
        trees = tmp_path / "trees"
        for name, commit in (("main", MAIN), ("head", HEAD)):
            subprocess.run(["git", "archive", "--format=zip", "-o", str(kit / f"{name}.zip"), commit, "src"], check=True)
            zipfile.ZipFile(kit / f"{name}.zip").extractall(trees / name)
        ffmpeg = ffmpeg_of(kit)
        now = run(f"orders.py on origin/main of now, {MAIN}", kit / "orders.py", ffmpeg, trees / "main")
        probe = run(f"probe.py on origin/main of now, {MAIN}, and on the head, {HEAD}", kit / "probe.py", ffmpeg, trees / "main", trees / "head")
        monkeypatch.delenv("PYTHONPATH")
        merged = run("the tests of the shelf on the merge of the head with origin/main", "-m", "pytest", "-q", "-p", "no:cacheprovider", "src/ritmelli/storage/shelf")
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(clone)], check=False)
    held = {
        "item 4, base 2 of 7 and head 7 of 7": [each for each in card.splitlines() if each.endswith(" pass")] == ["2 of 7 pass", "7 of 7 pass"],
        "item 4, the tests of the shelf": "34 passed" in card,
        "the same tests by name": "34 passed" in names,
        "orders.py on origin/main of now, 2 of 7": "2 of 7 pass" in now,
        "probe.py on the head, 7 of 7": probe.rstrip().endswith("7 of 7 pass"),
        "the tests on the merge": "34 passed" in merged and "failed" not in merged,
    }
    with capfd.disabled():
        print("\n##### verdict", *(f"{'HELD' if right else 'NOT HELD'}: {name}" for name, right in held.items()), sep="\n", flush=True)
    assert all(held.values())
