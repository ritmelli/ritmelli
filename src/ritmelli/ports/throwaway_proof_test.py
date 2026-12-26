"""Throwaway: plays, skips and measures with the pinned ffmpeg.exe, on the head and on
the base, and prints the fields of each record. Run as a script, with PYTHONPATH on one
of the trees, it is one case; run by pytest, it opens each case and checks it."""

import contextlib
import hashlib
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import wave
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple

import pytest

HEAD = "2a29416e7552633151c03f2ade22b939456cb6bc"
BASE = "cda925b79901da92bb54cb0cac0806b0c49eb221"
PUBLIC = "https://github.com/ritmelli/ritmelli"
TONE = Path(__file__).with_name("throwaway_tone.webm")
TONE_S = 60
CANCELS = Path(__file__).with_name("throwaway_cancels.py")
CANCEL_PLANTS = {
    "ignored-before": (" or cancelled.is_set()", ""),
    "ends-every": (
        "if (child := self._children.get(cancelled)) is not None:",
        "for child in self._children.values():",
    ),
}
GOOD, PLANT = "ebur128=framelog=quiet", "ebur218"
PLANT_LINE = 256
WINDOWS = sys.platform == "win32"
ADDRESS = "127.0.0.1"


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__((ADDRESS, 0), Handler)
        self.sound = TONE.read_bytes()
        self.answers: list[str] = []
        self.cut = False
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        return f"http://{ADDRESS}:{self.server_address[1]}{path}"

    def handle_error(self, *_: object) -> None:
        pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def log_message(self, *_: object) -> None:
        pass

    def held(self) -> None:
        """Keeps the connection open, with no byte sent, until ffmpeg leaves."""
        with contextlib.suppress(OSError):
            while True:
                if select.select([self.connection], [], [], 0.5)[0]:
                    if not self.connection.recv(1024):
                        return

    def refuse(self, code: int) -> None:
        self.server.answers.append(str(code))
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def do_GET(self) -> None:
        with contextlib.suppress(OSError):
            self.answer()

    def answer(self) -> None:
        kind, _, value = self.path.strip("/").partition("/")
        self.close_connection = True
        if kind == "status":
            return self.refuse(int(value))
        if kind == "silent":
            self.server.answers.append("nothing")
            return self.held()
        if kind == "cut" and self.server.cut:
            return self.refuse(403)
        sound = self.server.sound
        asked = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        first = int(asked[1]) if asked else 0
        self.server.answers.append(f"{206 if asked else 200} from byte {first}")
        self.send_response(206 if asked else 200)
        self.send_header("Content-Type", "audio/webm")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(sound) - first))
        if asked:
            span = f"bytes {first}-{len(sound) - 1}/{len(sound)}"
            self.send_header("Content-Range", span)
        self.end_headers()
        if kind == "headers":
            return self.held()
        stop = len(sound)
        if kind in ("cut", "stall"):
            stop = len(sound) * int(value) // TONE_S
        if first >= stop:
            stop = len(sound)
        if kind == "cut" and stop < len(sound):
            return self.paced(sound[first:stop])
        self.wfile.write(sound[first:stop])
        self.wfile.flush()
        return self.held() if stop < len(sound) else None

    def paced(self, sound: bytes) -> None:
        """Sends the sound over about 4 s and closes. Only after that is ffmpeg refused:
        while it opens the stream, it also asks for the index at the end of the file."""
        step = len(sound) // 40 + 1
        for start in range(0, len(sound), step):
            self.wfile.write(sound[start : start + step])
            self.wfile.flush()
            time.sleep(0.1)
        time.sleep(0.5)
        self.server.answers.append("cut")
        self.server.cut = True


def script(case: str, ffmpeg: Path, scratch: Path) -> None:
    from ritmelli import diagnostics
    from ritmelli.audio.growing import Growing
    from ritmelli.audio.messages import BLOCK, RATE
    from ritmelli.diagnostics import calls
    from ritmelli.ports.ffmpeg import run

    records: list[dict[str, Any]] = []
    calls.record_with(records.append)
    server = Server()
    spawned: list[Any] = []

    def keeping(opens: Callable[..., Any]) -> Callable[..., Any]:
        def opened(*args: Any) -> Any:
            spawned.append(opens(*args))
            return spawned[-1]

        return opened

    run.spawn = keeping(run.spawn)
    run.spawn_below_normal_with_stderr = keeping(run.spawn_below_normal_with_stderr)
    source = Path(run.__file__).read_text("utf-8")
    planted = f'"{PLANT}=' in source

    def say(name: str, **found: Any) -> None:
        time.sleep(0.2)
        told = json.dumps(records, default=float)
        address = ADDRESS in told or "http:" in told
        line = {"case": name, **found, "records": [*records], "address": address}
        print(json.dumps(line, default=float), flush=True)
        records.clear()

    def ended(decoder: Any, got: list[int]) -> str:
        try:
            while (block := decoder.read(BLOCK)) is not None:
                got[0] += len(block)
        except RuntimeError as error:
            return f"{type(error).__name__}: {error}"
        finally:
            decoder.close()
        return "no error"

    def play(name: str, stream: str, seconds: float = 0.0) -> None:
        server.answers.clear()
        server.cut = False
        began = time.monotonic()
        got = [0]
        end = ended(run.decoder(ffmpeg)(stream, seconds), got)
        took = round(time.monotonic() - began, 2)
        answers = [*server.answers]
        say(name, frames_read=got[0], end=end, took=took, server=answers)

    def skips(name: str, count: int, opens: Callable[[], str], quiet: float) -> None:
        ends = dict[str, int]()
        alive = stuck = 0
        heard = list[int]()
        for _ in range(count):
            decoder = run.decoder(ffmpeg)(opens(), 0.0)
            child, got, end = spawned[-1], [0], list[str]()

            def read(decoder: Any = decoder, got: Any = got, end: Any = end) -> None:
                end.append(ended(decoder, got))

            reader = threading.Thread(target=read)
            reader.start()
            last, since = -1, time.monotonic()
            limit = since + 4
            while time.monotonic() < limit and (
                time.monotonic() - since < quiet or (name == "stall" and not got[0])
            ):
                if got[0] != last:
                    last, since = got[0], time.monotonic()
                time.sleep(0.01)
            alive += child.wait(0) is None
            stuck += reader.is_alive()
            heard.append(got[0])
            decoder.close()
            reader.join()
            ends[end[0]] = ends.get(end[0], 0) + 1
        time.sleep(1.5)
        say(
            f"{count} skips, {name}",
            ffmpeg_alive=alive,
            read_stuck=stuck,
            frames_read=[min(heard), max(heard)],
            ends=ends,
        )

    def measure(stream: str, stops: str | None) -> tuple[bool | None, Any]:
        done, got = threading.Event(), list[float | None]()

        def told(value: float | None) -> None:
            got.append(value)
            done.set()

        loudness = run.FileLoudness(ffmpeg)
        spawned.clear()
        stop = loudness.measure(stream, told)
        alive = None
        if stops is not None:
            while not spawned:
                time.sleep(0.01)
            time.sleep(0.3)
            alive = spawned[-1].wait(0) is None and not done.is_set()
            stop() if stops == "one" else loudness.stop()
        done.wait(60)
        time.sleep(1.5 if stops else 0.5)
        return alive, got

    version = subprocess.run([ffmpeg, "-version"], capture_output=True, check=True)
    say(
        "tree",
        planted=planted,
        records_ffmpeg="diagnostics.child" in source,
        ffmpeg=version.stdout.decode().split(" Copyright")[0],
        module=Path(run.__file__).relative_to(scratch).as_posix(),
        told=diagnostics.__name__,
    )
    if case == "refused":
        play("403 at once", server.url("/status/403"))
        import queue

        from ritmelli.ports.analysis import run as analysis
        from ritmelli.ports.analysis.effects import AnalyzeTrack

        answers = queue.SimpleQueue[Any]()
        analysis.use(ffmpeg, None)
        asked = AnalyzeTrack("a", server.url("/status/403"), float(TONE_S))
        analysis.analyze_track(asked, answers.put)
        say("analysis of the 403", reason=answers.get(timeout=60).reason)
    elif case == "play":
        for code in (403, 503, 400, 401, 404, 429, 410):
            play(f"{code} at once", server.url(f"/status/{code}"))
        for turn in (1, 2, 3):
            play(f"connection with no answer, {turn}", server.url("/silent"))
        play("connection with headers and no sound", server.url("/headers"))
        play("cut after 20 s, 403 on the way back", server.url("/cut/20"))
        play("file opened past its end", str(TONE), TONE_S + 30.0)
        play("control: the whole stream", server.url("/good"))
        play("control: the whole file", str(TONE))
    elif case == "volume":
        _, got = measure(str(TONE), None)
        say("volume of a good file", volume=got)
    elif case == "quiet":
        skips("stall", 20, lambda: server.url("/stall/3"), 0.3)
        first = scratch / "first.webm"
        first.write_bytes(TONE.read_bytes()[:200])
        busy = [True]

        def spin() -> None:
            count = 0
            while busy:
                count += 1

        for _ in range(2):
            threading.Thread(target=spin, daemon=True).start()
        skips("download", 20, lambda: Growing(str(first)), 0.3)
        skips("download again", 100, lambda: Growing(str(first)), 0.1)
        busy.clear()
        long = scratch / "long.wav"
        with wave.open(str(long), "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", ""))
            second = b"".join(
                (((n * 440 * 65536 // RATE) % 20000) - 10000).to_bytes(
                    2, "little", signed=True
                )
                * 2
                for n in range(RATE)
            )
            for _ in range(1200):
                out.writeframesraw(second)
        for stops in ("one", "all"):
            alive, got = measure(str(long), stops)
            say(f"volume stopped, {stops}", ffmpeg_alive=alive, volume=got)
        long.unlink()
        found = run.duration_of(ffmpeg, server.url("/good"), 20.0)
        time.sleep(1.5)
        say("duration of a good stream", duration=found)
        play("control: 403 at once", server.url("/status/403"))


class Trees(NamedTuple):
    ffmpeg: Path
    scratch: Path


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    root = Path(__file__).parents[3]
    return subprocess.run(["git", *args], cwd=root, capture_output=True)


def pinned(folder: Path) -> Path:
    build = Path(__file__).parents[3] / "installer/build.ps1"
    pin = re.search(
        r"Url = '([^']+/ffmpeg\.exe)'\s+Sha = '([0-9a-f]{64})'", build.read_text("utf-8")
    )
    assert pin
    target = folder / "ffmpeg.exe"
    for wait in (2, 5, 10, 20, 30, 0):
        try:
            with urllib.request.urlopen(pin[1], timeout=20) as got:
                target.write_bytes(got.read())
            break
        except OSError as error:
            print(f"the download failed: {error}")
            time.sleep(wait)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == pin[2]
    print(f"ffmpeg.exe of installer/build.ps1, sha256 {pin[2]}")
    return target


@pytest.fixture(scope="module")
def trees(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Trees]:
    scratch = tmp_path_factory.mktemp("proof")
    for name, commit in (("head", HEAD), ("base", BASE)):
        if git("cat-file", "-e", f"{commit}^{{commit}}").returncode:
            assert not git("fetch", "-q", "--depth=1", PUBLIC, commit).returncode
        packed = scratch / f"{name}.tar"
        done = git("archive", "--format=tar", "-o", str(packed), commit, "src")
        assert not done.returncode
        with tarfile.open(packed) as tar:
            tar.extractall(scratch / name, filter="data")
        shutil.copytree(scratch / name, scratch / f"{name}-planted")
        run = scratch / f"{name}-planted/src/ritmelli/ports/ffmpeg/run.py"
        source = run.read_text("utf-8")
        assert source.count(GOOD) == 1
        if name == "head":
            assert GOOD in source.splitlines()[PLANT_LINE - 1]
        run.write_text(source.replace("ebur128=framelog", "ebur218=framelog"), "utf-8")
    for name, (old, new) in CANCEL_PLANTS.items():
        shutil.copytree(scratch / "head", scratch / name)
        run = scratch / name / "src/ritmelli/ports/ffmpeg/run.py"
        source = run.read_text("utf-8")
        assert source.count(old) == 1
        run.write_text(source.replace(old, new), "utf-8")
    other = os.environ.get("PROOF_FFMPEG")
    yield Trees(Path(other) if other else pinned(scratch), scratch)
    shutil.rmtree(scratch, ignore_errors=True)


type Lines = dict[str, dict[str, Any]]


def case(trees: Trees, tree: str, name: str) -> Lines:
    source = trees.scratch / tree / "src"
    done = subprocess.run(
        [sys.executable, "-P", __file__, name, str(trees.ffmpeg), str(trees.scratch)],
        env=os.environ | {"PYTHONPATH": str(source), "PYTHONUTF8": "1"},
        capture_output=True,
        timeout=240,
    )
    lines = [json.loads(line) for line in done.stdout.decode().splitlines()]
    print(f"\n=== {name} on {tree}: exit {done.returncode}")
    for line in lines:
        print(json.dumps(line))
    if done.returncode:
        failed = done.stderr.decode(errors="replace").splitlines()
        print([each for each in failed if each.startswith("  File")][-3:], failed[-1:])
    assert done.returncode == 0
    assert lines[0]["module"] == f"{tree}/src/ritmelli/ports/ffmpeg/run.py"
    assert not any(line["address"] for line in lines)
    return {line["case"]: line for line in lines}


def numbers(line: dict[str, Any]) -> dict[str, float]:
    [record] = line["records"]
    assert (record["kind"], record["process"]) == ("child", "ffmpeg")
    assert record["opens"] is False
    return record["numbers"]


def has(line: dict[str, Any], **wanted: float) -> bool:
    got = numbers(line)
    return all(got.get(name) == value for name, value in wanted.items())


pytestmark = [
    pytest.mark.timeout(270),
    pytest.mark.skipif(
        not WINDOWS and "PROOF_FFMPEG" not in os.environ, reason="the Windows runner"
    ),
]


def test_item_1_and_the_text_of_item_5(
    trees: Trees, capsys: pytest.CaptureFixture[str]
) -> None:
    with capsys.disabled():
        head = case(trees, "head", "play")
        analyses = {t: case(trees, t, "refused") for t in ("head", "base")}
        before = analyses["base"]["403 at once"]
    refused = head["403 at once"]
    if WINDOWS:
        assert has(refused, exit=3436169992, http=403, frames=0)
        failed = head["503 at once"]
        assert has(failed, exit=2812791304, frames=0)
        assert "http" not in numbers(failed)
        for code in (400, 401, 404, 429):
            assert has(head[f"{code} at once"], http=code, frames=0)
        assert "http" not in numbers(head["410 at once"])
        text = "ffmpeg did not exit with code 0: 3436169992"
        assert refused["end"] == f"FfmpegFailed: {text}"
        assert before["end"] == f"RuntimeError: {text}"
        name = "analysis of the 403"
        assert analyses["head"][name]["reason"] == f"FfmpegFailed: {text}"
        assert analyses["base"][name]["reason"] == f"RuntimeError: {text}"
    assert before["records"] == []
    for turn in (1, 2, 3):
        silent = head[f"connection with no answer, {turn}"]
        assert has(silent, frozen=1, frames=0) and silent["server"] == ["nothing"]
    assert has(head["connection with headers and no sound"], frozen=1, frames=0)
    cut = head["cut after 20 s, 403 on the way back"]
    assert (cut["end"], cut["records"]) == ("no error", [])
    assert set(cut["server"][cut["server"].index("cut") + 1 :]) == {"403"}
    assert "403" not in cut["server"][: cut["server"].index("cut")]
    assert 18 * 48000 < cut["frames_read"] < 22 * 48000
    assert has(head["file opened past its end"], exit=0, frames=0)
    for name in ("control: the whole stream", "control: the whole file"):
        assert (head[name]["end"], head[name]["records"]) == ("no error", [])


def test_item_2(trees: Trees, capsys: pytest.CaptureFixture[str]) -> None:
    name = "volume of a good file"
    with capsys.disabled():
        found = {
            tree: case(trees, tree, "volume")[name]
            for tree in ("head", "head-planted", "base", "base-planted")
        }
    assert found["head"]["volume"] == found["base"]["volume"] != [None]
    assert found["head-planted"]["volume"] == found["base-planted"]["volume"] == [None]
    assert has(found["head-planted"], measures_loudness=1)
    assert numbers(found["head-planted"])["exit"] != 0
    for tree in ("head", "base", "base-planted"):
        assert found[tree]["records"] == []


def test_item_3(trees: Trees, capsys: pytest.CaptureFixture[str]) -> None:
    with capsys.disabled():
        head = case(trees, "head", "quiet")
    for name, count in (("stall", 20), ("download", 20), ("download again", 100)):
        skipped = head[f"{count} skips, {name}"]
        assert (skipped["ffmpeg_alive"], skipped["read_stuck"]) == (count, count)
        assert skipped["records"] == []
    for stops in ("one", "all"):
        stopped = head[f"volume stopped, {stops}"]
        assert (stopped["ffmpeg_alive"], stopped["volume"]) == (True, [None])
        assert stopped["records"] == []
    good = head["duration of a good stream"]
    assert abs(good["duration"] - TONE_S) < 0.5 and good["records"] == []
    assert len(head["control: 403 at once"]["records"]) == 1


def cancels(trees: Trees, tree: str) -> list[str]:
    done = subprocess.run(
        [sys.executable, "-P", str(CANCELS), str(trees.ffmpeg)],
        env=os.environ
        | {"PYTHONPATH": str(trees.scratch / tree / "src"), "PYTHONUTF8": "1"},
        capture_output=True,
        timeout=200,
    )
    lines = done.stdout.decode().splitlines()
    print(f"\n=== cancels.py on {tree}: exit {done.returncode}")
    print("\n".join(lines))
    if done.returncode:
        print([each[-300:] for each in done.stderr.decode().splitlines()[-1:]])
    assert done.returncode == 0
    assert ADDRESS not in "".join(lines)
    return lines


def test_item_7(trees: Trees, capsys: pytest.CaptureFixture[str]) -> None:
    with capsys.disabled():
        digest = hashlib.sha256(CANCELS.read_bytes().replace(b"\r\n", b"\n"))
        print(f"\ncancels.py, sha256 {digest.hexdigest()}")
        gone, early, both = cancels(trees, "head")
        _, ignored, _ = cancels(trees, "ignored-before")
        *_, every = cancels(trees, "ends-every")
    assert gone.startswith("not cancelled: 1 opened ffmpeg, 1 records {")
    assert "'measures_loudness': 1" in gone
    start = "50 cancelled before they start: 50 None, "
    assert early == f"{start}0 opened ffmpeg, 0 records"
    assert ignored.startswith(f"{start}50 opened ffmpeg, 50 records")
    two = "two of one file, the first cancelled: None "
    assert re.fullmatch(rf"{two}-\d+\.\d 2 opened ffmpeg, 0 records", both)
    assert every == f"{two}None 2 opened ffmpeg, 0 records"


if __name__ == "__main__":
    script(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]).resolve())
