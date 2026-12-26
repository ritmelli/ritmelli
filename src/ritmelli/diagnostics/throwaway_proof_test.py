"""Item 2 with another program, not a handle of this process, holding the full file, and the source half of item 4."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

from ritmelli.diagnostics import journal

CEILING = (2 << 20) + (256 << 10)
HOLD = "import sys; f = open(sys.argv[1], 'rb'); print('held', flush=True); sys.stdin.read()"
PC = "http://127.0.0.1:8799"


def lines(file):
    return [json.loads(line) for line in file.read_bytes().splitlines()]


def until(done, seconds=20.0):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it waited too long"
        time.sleep(0.02)


def checks():
    wrong = []

    def check(what, ok):
        print(("ok    " if ok else "WRONG ") + what)
        if not ok:
            wrong.append(what)

    return wrong, check


@pytest.mark.timeout(90)
def test_another_program_holds_the_full_file(monkeypatch, capsys):
    monkeypatch.setattr(journal, "PULSE_S", 0.5)
    wrong, check = checks()
    with capsys.disabled():
        print("\n======== item 2, held by another program")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            file = Path(folder) / journal.FILE
            aside = Path(f"{file}.previous")
            given = 0

            def put(count):
                nonlocal given
                for _ in range(count):
                    made.put({"n": given, "pad": "x" * 1000})
                    given += 1

            made = journal.Journal(Path(folder), {})
            until(lambda: file.exists() and file.stat().st_size)
            start = lines(file)[0]
            holder = subprocess.Popen([sys.executable, "-c", HOLD, str(file)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            print(f"process {holder.pid} says {holder.stdout.readline().decode().strip()!r}")
            put(2600)
            until(lambda: made._waiting.qsize() == 0)
            sizes = []
            for _ in range(5):
                time.sleep(0.6)
                put(1)
                time.sleep(0.05)
                sizes.append(file.stat().st_size)
            print(f"the size after each of five tries: {sizes}, the ceiling is {CEILING}")
            check("it stops at 2.25 MiB, with no room for one line more", len(set(sizes)) == 1 and CEILING - 1100 < sizes[0] <= CEILING)
            try:
                file.replace(aside)
                check("Windows refuses to move the held file", False)
            except PermissionError as error:
                check(f"Windows refuses to move the held file: {error.strerror}", True)
            check("no copy yet", not aside.exists())
            holder.stdin.close()
            holder.wait(10)
            time.sleep(0.6)
            put(3)
            until(aside.exists)
            made.end("closed")
            made._thread.join(10)
            told, old = lines(file), lines(aside)
            end = told[-1]
            print(f"let go: the copy has {aside.stat().st_size} bytes, the new file has {[each.get('kind', each.get('n')) for each in told]}, lost {end['lost']}")
            check("the full file went aside whole", aside.stat().st_size == sizes[0])
            check("the new file begins with the same start line", told[0] == start == old[0])
            check("the lines come back, in order", [each["n"] for each in told[1:-1]] == [given - 3, given - 2, given - 1])
            check("the end line counts each line that is missing", len(old) - 1 + len(told) - 2 + end["lost"] == given)
        print("ITEM 2, held by another program: " + ("WRONG" if wrong else "OK"))
    assert not wrong


def answers(path, body=None):
    try:
        asked = urllib.request.Request(PC + path, body, {"Content-Type": "application/json"}, method="POST" if body else "GET")
        return urllib.request.urlopen(asked, timeout=5).status == 200
    except OSError:
        return False


@pytest.mark.timeout(240)
def test_the_app_from_the_source_says_no_build(tmp_path, capsys):
    wrong, check = checks()
    where = os.environ | {"LOCALAPPDATA": str(tmp_path / "local"), "XDG_CACHE_HOME": str(tmp_path / "cache")}
    for name in ("local", "cache"):
        (tmp_path / name).mkdir()
    with capsys.disabled(), (tmp_path / "out.txt").open("wb") as out:
        print("\n======== item 4, the app from the source")
        app = subprocess.Popen([sys.executable, "-m", "ritmelli.app"], env=where, stdout=out, stderr=out)
        try:
            until(lambda: app.poll() is not None or answers("/api/contract"), 90)
            until(lambda: app.poll() is not None or answers("/api/command/focus_window", b"{}"), 60)
            print(f"it answers on 8799: {app.poll() is None}; shutdown: {answers('/api/command/shutdown', b'{}')}")
            print(f"exit code {app.wait(40)}")
        finally:
            if app.poll() is None:
                app.kill()
            print("--- its output")
            print((tmp_path / "out.txt").read_text("utf-8", "replace")[-3000:])
        file = tmp_path / "local" / "Ritmelli" / "logs" / journal.FILE
        print("--- diagnostics.jsonl")
        print(file.read_text("utf-8")[:4000])
        told = lines(file)
        windows = ".".join(map(str, sys.getwindowsversion().platform_version))
        check(f"windows {told[0]['windows']}, pid {told[0]['pid']}", told[0]["kind"] == "start" and told[0]["windows"] == windows)
        check("no version, commit or channel", not {"version", "commit", "channel"} & set(told[0]))
        check("no fault in build", not [each for each in told if each.get("where") == "build"])
        print("ITEM 4, from the source: " + ("WRONG" if wrong else "OK"))
    assert not wrong
