"""A measure on Windows, on a scratch branch that is closed with no merge."""

import io
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

FILES = {
    'orders.py': r'''"""Two downloads in one folder, in every order that can lose or mix a file: python orders.py <tree>...
Each download is a process of its own, with the real yt-dlp and a sound from 127.0.0.1: Y from
YouTube, B from BitChute and D from a direct link. A case says how each of the two has to end.
It passes when each one that ends well gives a name of its own, whose file is whole and has only
the letter of its site, each other one fails as the case says, what was in the folder is as it
was, and nothing else is there but the parts the case names."""
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ID, SIZE = "UGlrF9o9b-Q", 60000
WATCH, LIVE = f"https://www.youtube.com/watch?v={ID}", f"https://www.youtube.com/live/{ID}"
CHUTE = f"https://www.bitchute.com/video/{ID}/"
OWN = re.compile(rf"{ID}~[0-9a-f]{{16}}\.webm(\.part)?")
CLOSED = "the app closed"
together = threading.Barrier(2)
verdicts = []


def child(site, link, folder, stop):
    from yt_dlp.extractor.bitchute import BitChuteIE
    from yt_dlp.extractor.youtube import YoutubeIE

    from ritmelli.sources.youtube.download import download

    kind = "together" if stop == "together" else "sound"
    for letter, site_of in (("Y", YoutubeIE), ("B", BitChuteIE)):
        site_of._real_extract = lambda self, _, letter=letter: {"id": ID, "title": self.ie_key(), "url": f"{site}/{letter}/{kind}.webm", "ext": "webm"}
    waits = [stop] if stop in ("fails", "goes on") else []

    def progress(_):
        if waits:
            print(os.getpid(), flush=True)
            sys.stdin.readline()
            if waits.pop() == "fails":
                raise BrokenPipeError(CLOSED)

    try:
        said = {"file": download(link, Path(folder), progress)["file"]}
    except Exception as error:
        said = {"failed": str(error).splitlines()[0][-60:]}
    print(json.dumps(said))


class Sound(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        letter = self.path[1:2] if self.path[2:3] == "/" else "D"
        if "together" in self.path and self.command == "GET":
            try:
                together.wait(20)
            except threading.BrokenBarrierError:
                together.reset()
        first = int((self.headers["Range"] or "bytes=0-")[6:].partition("-")[0])
        self.send_response(206 if first else 200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Content-Range", f"bytes {first}-{SIZE - 1}/{SIZE}")
        self.send_header("Content-Length", str(SIZE - first))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(letter.encode() * (SIZE - first))

    do_HEAD = do_GET


def start(tree, link, folder, stop="no"):
    env = os.environ | {"PYTHONPATH": str(Path(tree).resolve() / "src")}
    asked = [sys.executable, __file__, "--child", site, link, str(folder), stop]
    begun = subprocess.Popen(asked, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    if stop in ("fails", "goes on"):
        begun.paused = int(begun.stdout.readline())
    return begun


def ended(download):
    return json.loads(download.communicate("\n", timeout=60)[0].splitlines()[-1])


def letters(data):
    return {chr(each): data.count(each) for each in sorted(set(data))}


def judge(case, folder, old, *ends, parts=0, clean=True):
    """Each of ends is what a download said, and the letter of its site or how it has to fail."""
    there = {each.name: each.read_bytes() for each in sorted(folder.iterdir())}
    rest = {name: data for name, data in there.items() if name not in old}
    good = [said["file"] for said, _ in ends if "file" in said]
    right = len(set(good)) == len(good) and all(there.get(name) == data for name, data in old.items())
    for said, expected in ends:
        if len(expected) == 1:
            right = right and rest.pop(said.get("file"), b"") == expected.encode() * SIZE
        else:
            right = right and said.get("failed", "").endswith(expected)
    right = right and clean and len(rest) == parts and all(OWN.fullmatch(name) and name.endswith(".part") for name in rest)
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {case}: said {[said for said, _ in ends]}, folder {({name: letters(data) for name, data in there.items()})}", flush=True)


def listing(folder, allowed):
    """Writes and searches stay allowed. Only the list of the folder is refused."""
    if sys.platform == "win32":
        change = ["/remove:d", "*S-1-1-0"] if allowed else ["/deny", "*S-1-1-0:(RD)"]
        subprocess.run(["icacls", str(folder), *change], check=True, capture_output=True)
    else:
        folder.chmod(0o755 if allowed else 0o333)
    try:
        os.listdir(folder)
    except PermissionError:
        return False
    return True


def cases(tree, new):
    print(f"== {Path(tree).name}", flush=True)
    dotted = f"{site}/{ID}.en.mp3"
    for name, link, letter in (("a direct link that ends in <id>.en.mp3", dotted, "D"), ("the same video", LIVE, "Y")):
        for stop, end in (("fails", CLOSED), ("goes on", "Y")):
            first = start(tree, WATCH, folder := new(), stop)
            second = ended(start(tree, link, folder))
            judge(f"one paused, {name} ends, and the first {stop}", folder, {}, (ended(first), end), (second, letter))
    for number in range(5):
        folder = new()
        both = [start(tree, link, folder, "together") for link in (WATCH, LIVE)]
        judge(f"two of one video, both answers let go together, {number + 1}", folder, {}, *((ended(each), "Y") for each in both))
    for name, link, letter in (("BitChute", CHUTE, "B"), ("a direct link", f"{site}/{ID}.webm", "D")):
        for links in (((link, letter), (WATCH, "Y")), ((WATCH, "Y"), (link, letter))):
            folder = new()
            order = f"{name}, then YouTube" if links[0][0] == link else f"YouTube, then {name}"
            judge(f"one id, {order}", folder, {}, *((ended(start(tree, each, folder)), sound) for each, sound in links))
    for name, data in ((f"{ID}.webm", b"B" * SIZE), (f"{ID}.webm.part", b"B" * 15360)):
        (folder := new()).joinpath(name).write_bytes(data)
        listed = listing(folder, False)
        said = ended(start(tree, WATCH, folder))
        listing(folder, True)
        judge(f"a folder that lists nothing ({not listed}) with an old {name} of BitChute", folder, {name: data}, (said, "Y"), clean=not listed)
    listed = listing(folder := new(), False)
    first = ended(start(tree, WATCH, folder, "fails"))
    second = ended(start(tree, WATCH, folder))
    listing(folder, True)
    judge(f"a folder that lists nothing ({not listed}), one fails, and the next one starts again", folder, {}, (first, CLOSED), (second, "Y"), parts=1, clean=not listed)
    first = start(tree, WATCH, folder := new(), "goes on")
    os.kill(first.paused, signal.SIGTERM)
    first.communicate()
    judge("one killed in the middle, and the next one starts again", folder, {}, (ended(start(tree, WATCH, folder)), "Y"), parts=1)


if sys.argv[1] == "--child":
    child(*sys.argv[2:])
    sys.exit()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sound)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    for tree in sys.argv[1:]:
        cases(tree, lambda: Path(tempfile.mkdtemp(dir=made)))
print(f"{sum(verdicts)} of {len(verdicts)} pass")
sys.exit(not all(verdicts))
''',
    'unlisted.py': r'''"""unlisted.py <orders.py> <tree>...: orders.py on each tree, with the backup privilege off, as in a process
of a person. Git Bash, the shell of this job, turns it on for an administrator, and with it Windows
lists also a folder that refuses to be listed."""
import ctypes
import os
import subprocess
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path


class Luid(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]


class Privilege(ctypes.Structure):
    _fields_ = [("count", wintypes.DWORD), ("luid", Luid), ("attributes", wintypes.DWORD)]


def turn_off(name):
    advapi, kernel = (ctypes.WinDLL(each, use_last_error=True) for each in ("advapi32", "kernel32"))
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(Luid)]
    advapi.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(Privilege), wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    token, luid = wintypes.HANDLE(), Luid()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x28, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not advapi.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
        raise ctypes.WinError(ctypes.get_last_error())
    ctypes.set_last_error(0)
    done = advapi.AdjustTokenPrivileges(token, False, ctypes.byref(Privilege(1, luid, 0)), 0, None, None)
    if not done or ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())


def say(when):
    whoami = Path(os.environ["SystemRoot"], "System32", "whoami.exe")
    said = subprocess.run([str(whoami), "/priv", "/fo", "csv"], capture_output=True, text=True).stdout
    states = [line.split(",")[0].strip('"') + " " + line.split(",")[-1].strip('"') for line in said.splitlines() if "SeBackup" in line or "SeRestore" in line]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        subprocess.run(["icacls", folder, "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True)
        try:
            found = f"lists it: {os.listdir(folder)}"
        except PermissionError as refused:
            found = f"does not list it: {refused.strerror}"
        subprocess.run(["icacls", folder, "/remove:d", "*S-1-1-0"], check=True, capture_output=True)
    print(f"{when}: {states}, a folder with the list denied: this process {found}", flush=True)


say("as the job starts it")
for name in ("SeBackupPrivilege", "SeRestorePrivilege"):
    turn_off(name)
say("with both off")
for tree in sys.argv[2:]:
    done = subprocess.run([sys.executable, "-u", sys.argv[1], tree], capture_output=True, text=True, encoding="utf-8")
    print((done.stdout + done.stderr[-3000:]).replace(str(Path(tree).parent), "<folder>"), "exit", done.returncode, flush=True)
''',
}
YOUTUBE = "src/ritmelli/sources/youtube"
MEASURED = sys.platform == "win32" and os.environ.get("GITHUB_JOB") == "pytest"
KEPT = "each.read_bytes() for each in folder.iterdir()"
APART = {"direct_link_test.py": [(KEPT, KEPT + ' if each.name != "visitor.json"')]}
REAL = {"download_test.py": [('monkeypatch.setattr(sys, "platform", "linux")', "pass")]}
NAMES = {
    "own_file_test.py": [
        ("kept(tmp_path).keys() - others.keys()", "{each.name for each in tmp_path.iterdir()} - others.keys()"),
        ("parts.extend(kept(tmp_path))", "parts.extend(each.name for each in tmp_path.iterdir())"),
    ]
}
COPIES = {
    "as they are": {},
    "without the file of the visitor, which the fixture puts in the folder": APART,
    "the same, and with the real platform": APART | REAL,
    "the same as the second, and only names read during a download": APART | NAMES,
}


@pytest.mark.skipif(not MEASURED, reason="it measures how Windows holds a file")
@pytest.mark.timeout(480)
def test_measure(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    trees = dict[str, Path]()
    for name, commit in (("base", "HEAD^1"), ("head", "HEAD")):
        packed = ["git", "archive", "--format=zip", commit]
        whole = subprocess.run(packed, check=True, capture_output=True).stdout
        trees[name] = tmp_path / name
        zipfile.ZipFile(io.BytesIO(whole)).extractall(trees[name])
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, "utf-8")
    folder = trees["head"] / YOUTUBE
    files = [f"{YOUTUBE}/{name}.py" for name in ("direct_link_test", "own_file_test")]
    tests = [sys.executable, "-u", "-m", "pytest", "-v", "--tb=line", "--durations=8", *files]
    of_head = os.environ | {"PYTHONPATH": str(trees["head"] / "src")}

    def run(name: str, command: list[str], place: Path | None = None) -> None:
        print(f"\n##### {name}", flush=True)
        began = time.monotonic()
        code = subprocess.run(command, cwd=place, env=of_head if place else None).returncode
        print(f"##### exit {code}, {time.monotonic() - began:.0f} s", flush=True)

    with capfd.disabled():
        run("the commits: main, the head", ["git", "rev-parse", "HEAD^1", "HEAD^2"])
        run("the folder in each", ["git", "rev-parse", f"HEAD^1:{YOUTUBE}", f"HEAD:{YOUTUBE}"])
        if sys.platform == "win32":
            run("a folder that does not list", [sys.executable, "-u", *map(str, (tmp_path / "unlisted.py", tmp_path / "orders.py", *trees.values()))])
        for name, swaps in COPIES.items():
            before = {each: (folder / each).read_text("utf-8") for each in swaps}
            for each, changes in swaps.items():
                text = before[each]
                for old, new in changes:
                    assert text.count(old) == 1, old
                    text = text.replace(old, new)
                (folder / each).write_text(text, "utf-8")
            run(f"the tests of the PR, {name}", tests, trees["head"])
            for each, text in before.items():
                (folder / each).write_text(text, "utf-8")
