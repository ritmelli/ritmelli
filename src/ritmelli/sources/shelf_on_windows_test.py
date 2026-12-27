"""One item of the proof card on Windows, on a scratch branch that is closed with no merge."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

BASE = "9e3cfc362da833707dfc4baec0acedc6ff681f66"
HEAD = "137defe6b84af5ee8533c9700e9188a666541e7b"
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
passes when FindAudio gives a whole file after each download but the first and the folder
holds the files the case says. It runs on Linux and on Windows."""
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
    print(f"{sum(verdicts)} of {len(verdicts)} pass", flush=True)


if sys.argv[1] == "--in":
    cases(Path(sys.argv[2]), sys.argv[3])
else:
    for tree in sys.argv[2:]:
        env = os.environ | {"PYTHONPATH": str(Path(tree).resolve() / "src")}
        subprocess.run([sys.executable, __file__, "--in", sys.argv[1], Path(tree).name], env=env, check=True)
''',
}
SUMS = {
    'windows.py': '694cc1a0678d4488c4f0c7c5f88d1e48f951fd5fff59ab296480e7782c59d7c0',
    'orders.py': '8124fec78f37c0e02a5bf04c0ada2aad1a891aea36e0cfe7d22f990b3f3d1b2a',
}


@pytest.mark.skipif(os.environ.get("GITHUB_JOB") != "pytest", reason="only the Windows pytest job runs it")
@pytest.mark.timeout(300)
def test_the_item_on_windows(tmp_path: Path, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONUTF8", "1")
    kit, clone = tmp_path / "kit", tmp_path / "clone"
    kit.mkdir()
    for name, text in FILES.items():
        (kit / name).write_bytes(text.encode())
        assert hashlib.sha256((kit / name).read_bytes()).hexdigest() == SUMS[name]

    def run(title: str, *args: object) -> str:
        done = subprocess.run([sys.executable, *map(str, args)], cwd=clone, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        said = done.stdout.replace(str(tmp_path), "<folder>").rstrip()
        with capfd.disabled():
            print(f"\n##### {title}\n{said}\n##### exit {done.returncode}", flush=True)
        return done.stdout

    subprocess.run(["git", "fetch", "--quiet", "--depth=1", "origin", BASE, HEAD], check=True)
    subprocess.run(["git", "worktree", "add", "--quiet", "--detach", str(clone), HEAD], check=True)
    try:
        monkeypatch.setenv("PYTHONPATH", str(clone / "src"))
        said = "import subprocess as s, ritmelli.storage.shelf.run as r; print(r.__file__); print(s.check_output(['git', 'log', '-1', '--format=%H'], text=True), s.check_output(['git', 'status', '--short'], text=True))"
        run("the checkout under test", "-c", said)
        card = run(f"python windows.py {BASE} {HEAD}", kit / "windows.py", BASE, HEAD)
        names = run("the same tests, by name", "-m", "pytest", "-v", "-p", "no:cacheprovider", "src/ritmelli/storage/shelf")
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(clone)], check=False)
    counts = [each for each in card.splitlines() if each.endswith(" pass")]
    exits = [each for each in card.splitlines() if each.startswith("exit ")]
    held = {
        "the base ends with 1 of 6 pass, the head with 6 of 6 pass": counts == ["1 of 6 pass", "6 of 6 pass"],
        "the tests of the shelf pass": "34 passed" in card and "failed" not in card and exits == ["exit 0", "exit 0"],
        "the same tests by name": "34 passed" in names and "FAILED" not in names,
    }
    with capfd.disabled():
        print("\n##### result", *(f"{'HELD' if right else 'NOT HELD'}: {name}" for name, right in held.items()), sep="\n", flush=True)
    assert all(held.values())
