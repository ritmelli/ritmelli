"""A measure on Windows, on a scratch branch that is closed with no merge."""

import subprocess
import sys
from pathlib import Path

import pytest

FILES = {
    'server.py': r'''"""Answers every host on one local port, over TLS: BitChute, SoundCloud and YouTube for the
real yt-dlp. The bytes of a site are its own letter, B, S or Y, so a file tells where it came
from; with SCRATCH_WAVE they come after a WAV header, so ffmpeg decodes it. The id of a video
says how its site behaves, and the log goes to stderr."""
import http.server
import io
import json
import os
import re
import ssl
import sys
import time
import wave
from collections import Counter
from urllib.parse import parse_qs, urlsplit

WAVE = "SCRATCH_WAVE" in os.environ
SIZE = 600044 if WAVE else 60000
VISITOR = "scratch-visitor"
LOG = 'ytcfg.set({"VISITOR_DATA": "%s"});' % VISITOR
asked = Counter()


def body(letter):
    if not WAVE:
        return letter * SIZE
    made = io.BytesIO()
    with wave.open(made, "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", None))
        out.writeframes(letter * (SIZE - 44))
    return made.getvalue()


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        print(self.headers.get("Host"), self.command, self.path[:90], self.headers.get("Range") or "", file=sys.stderr, flush=True)

    def answer(self, body, kind="application/json", status=200, more=()):
        body = json.dumps(body).encode() if isinstance(body, dict) else body
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), *more):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def cut(self, whole, pause):
        """The first third and then the end of the connection, or the whole of it one bit at a time."""
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(SIZE))
        self.end_headers()
        for at in range(0, SIZE if pause else SIZE // 3, 2000):
            self.wfile.write(whole[at : at + 2000])
            self.wfile.flush()
            time.sleep(pause)
        self.close_connection = True

    def media(self, letter, video):
        whole = body(letter)
        if self.command == "GET":
            asked[letter, video] += 1
            if letter == b"B" and video.startswith("trickle"):
                return self.cut(whole, 0.5)
            if (letter == b"B" and video.startswith("drop")) or (letter == b"Y" and video.startswith(f"cut{asked[letter, video]}")):
                return self.cut(whole, 0)
        part = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not part:
            return self.answer(whole, "video/mp4", more=[("Accept-Ranges", "bytes")])
        first, last = int(part[1]), min(int(part[2] or SIZE - 1), SIZE - 1)
        if first >= SIZE:
            return self.answer(b"", "video/mp4", 416, [("Content-Range", f"bytes */{SIZE}")])
        return self.answer(whole[first : last + 1], "video/mp4", 206, [("Content-Range", f"bytes {first}-{last}/{SIZE}")])

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        host, link = self.headers.get("Host", ""), urlsplit(self.path)
        name = link.path.rpartition("/")[2].partition(".")[0]
        if link.path.startswith("/media/"):
            self.media(link.path.split("/")[2].encode(), name)
        elif link.path.startswith("/hls/list/"):
            parts = "".join(f"#EXTINF:5,\n/hls/part/{name}/{n}.ts\n" for n in range(3))
            self.answer(f"#EXTM3U\n#EXT-X-TARGETDURATION:5\n{parts}#EXT-X-ENDLIST\n".encode(), "application/vnd.apple.mpegurl")
        elif link.path.startswith("/hls/part/"):
            video, whole = link.path.split("/")[3], body(b"Y")
            asked["part", video] += 1
            if video.startswith("cut") and asked["part", video] == 2:
                return self.cut(whole, 0)
            self.answer(whole[int(name) * SIZE // 3 :][: SIZE // 3], "video/mp2t")
        elif link.path.startswith("/hls/"):
            line = '#EXT-X-STREAM-INF:BANDWIDTH=128000,CODECS="avc1.42001E,mp4a.40.2",RESOLUTION=640x360'
            self.answer(f"#EXTM3U\n{line}\nhttps://rr1.googlevideo.com/hls/list/{name}.m3u8\n".encode(), "application/vnd.apple.mpegurl")
        elif host == "soundcloud.com":
            self.answer(b'<script crossorigin src="https://a-v2.sndcdn.com/app.js"></script>', "text/html")
        elif host == "a-v2.sndcdn.com":
            self.answer(b'client_id:"%s"' % (b"a" * 32), "text/javascript")
        elif link.path == "/resolve":
            track = int(re.search(r"\d+", parse_qs(link.query)["url"][0])[0])
            stream = {"url": f"https://api-v2.soundcloud.com/stream/{track}", "preset": "mp3_0_0", "format": {"protocol": "progressive", "mime_type": "audio/mpeg"}}
            self.answer({"id": track, "title": f"The song of SoundCloud {track}", "duration": 180000, "user": {"username": "Artist"}, "media": {"transcodings": [stream]}})
        elif link.path.startswith("/stream/"):
            self.answer({"url": f"https://cf-media.sndcdn.com/media/S/{name}.mp3"})
        elif host.endswith(("youtube.com", "youtu.be")):
            self.answer(f"<html><title>YouTube</title><script>{LOG if host.startswith('music') else ''}</script></html>".encode(), "text/html")
        else:
            self.answer(b"no", "text/plain", 404)

    def do_POST(self):
        host = self.headers.get("Host", "")
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if "bitchute" in host:
            video = body.get("video_id", "")
            found = {"media_url": f"https://seed122.bitchute.com/media/B/{video}.mp4"}
            self.answer(found if self.path.endswith("/media") else {"video_name": f"The song of BitChute {video}", "duration": "3:00"})
        elif self.path.startswith("/youtubei/v1/player"):
            self.player(body["videoId"], self.headers.get("X-Goog-Visitor-Id") == VISITOR)
        else:
            self.answer({})

    def player(self, video, known):
        if video.startswith("nobot") and not known:
            return self.answer({"playabilityStatus": {"status": "LOGIN_REQUIRED", "reason": "Sign in to confirm you\u2019re not a bot"}})
        itag, kind = (251, 'audio/webm; codecs="opus"') if video.startswith(("webm", "fixture")) else (18, 'video/mp4; codecs="avc1.42001E, mp4a.40.2"')
        stream = {"itag": itag, "url": f"https://rr1.googlevideo.com/media/Y/{video}.mp4?itag={itag}", "mimeType": kind, "bitrate": 128000, "contentLength": str(SIZE), "quality": "medium", "audioQuality": "AUDIO_QUALITY_MEDIUM", "approxDurationMs": "180000"}
        given = {"formats" if itag == 18 else "adaptiveFormats": [stream]}
        if "HLS" in video:
            given = {"hlsManifestUrl": f"https://manifest.googlevideo.com/hls/{video}.m3u8"}
        details = {"videoId": video, "title": f"The song of YouTube {video}", "lengthSeconds": "180", "author": "Channel", "channelId": "UC0000000000000000000000"}
        return self.answer({"playabilityStatus": {"status": "OK"}, "videoDetails": details, "streamingData": given})


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(sys.argv[1], sys.argv[2])
server.socket = context.wrap_socket(server.socket, server_side=True)
print(server.server_port, flush=True)
server.serve_forever()
''',
    'windows.py': r'''"""On Windows, an old file that another process holds while the song downloads: which site each
byte of the answer is from. The first argument is the ffmpeg.exe of the deck, and each other one
a tree, or two as before=after: the one that leaves the file and the one that asks next. Each download
goes through the real child of the source, --source youtube, with the real yt-dlp."""
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ritmelli.ports.ffmpeg.run import decoder

ID, HELD = "UGlrF9o9b-Q", "import sys; f = open(sys.argv[1], 'ab'); print(1, flush=True); sys.stdin.read()"
ffmpeg = Path(sys.argv[1]).resolve()
verdicts = []


def ask(tree, target, folder):
    path = os.pathsep.join([str(Path(tree).resolve() / "src"), os.environ["PYTHONPATH"]])
    request = json.dumps({"id": 1, "op": "download", "target": target, "folder": str(folder)})
    child = subprocess.run(
        [sys.executable, "-m", "ritmelli.app", "--source", "youtube"], input=request + "\n",
        capture_output=True, text=True, encoding="utf-8", timeout=90, env=os.environ | {"PYTHONPATH": path},
    )
    return [each for each in map(json.loads, child.stdout.splitlines()) if "progress" not in each][-1]


class Deck:
    """The ffmpeg of the deck, opened as the app opens it, which waits for its reader."""

    def __init__(self, file):
        self.sound = decoder(ffmpeg)(str(file), 0.0)
        assert self.sound.read(1000) is not None

    def alive(self):
        return self.sound._child.wait(0) is None

    def close(self):
        self.sound.close()


class Writer:
    """The process that still writes a .part, opened as yt-dlp opens it."""

    def __init__(self, file):
        self.app = subprocess.Popen([sys.executable, "-c", HELD, str(file)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.app.stdout.readline()

    def alive(self):
        return self.app.poll() is None

    def close(self):
        self.app.communicate()


def locked(file):
    aside = file.with_name("moved")
    try:
        file.rename(aside)
    except PermissionError:
        return True
    aside.rename(file)
    return False


def letters(data):
    return dict(Counter(map(chr, data[44:])).most_common(3))


def judge(before, after, case, old, holder):
    was, holds = old.read_bytes(), holder(old)
    lock = locked(old)
    said = ask(after, ID, old.parent)
    there = old.exists() and old.read_bytes() == was and holds.alive()
    holds.close()
    answer = said.get("result", {}).get("file")
    heard = letters((old.parent / answer).read_bytes()) if answer else said.get("error")
    right = (lock or sys.platform != "win32") and there and heard == {"Y": 600000}
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, {case}: held {lock}, the held file whole {there}, answer {answer} {heard}, folder {sorted(each.name for each in old.parent.iterdir())}", flush=True)


for number, trees in enumerate(sys.argv[2:]):
    before, _, after = trees.partition("=")
    before, after = before or after, after or before
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        def folder(name):
            (Path(made) / name).mkdir()
            return Path(made) / name

        def old(name, file):
            """A file an older version left: the bytes of the other site."""
            other = folder(name + "0")
            whole = other / ask(before, f"https://www.bitchute.com/video/{ID}/", other)["result"]["file"]
            there = folder(name) / file
            there.write_bytes(whole.read_bytes()[: 200000 if file.endswith(".part") else None])
            return there

        a = folder("a")
        judge(before, after, "A the BitChute file the deck plays, then the YouTube video", a / ask(before, f"https://www.bitchute.com/video/{ID}/", a)["result"]["file"], Deck)
        judge(before, after, "D an old file of the same name on the deck", old("d", f"{ID}.mp4"), Deck)
        judge(before, after, "E an old .part another process holds", old("e", f"{ID}.mp4.part"), Writer)
        j = folder("j")
        judge(before, after, "J the YouTube file the deck plays, saved again", j / ask(before, ID, j)["result"]["file"], Deck)
        k, video = folder("k"), f"cut1abcdef{number}"
        said = ask(after, video, k)
        left = sorted(each.name for each in k.iterdir())
        again = ask(after, video, k)["result"]["file"]
        right = "error" in said and not left and letters((k / again).read_bytes()) == {"Y": 600000}
        verdicts.append(right)
        print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, K a YouTube download that drops leaves no .part, and the next one is whole: {said.get('error')}, left {left}, then {again} {letters((k / again).read_bytes())}", flush=True)
print(f"{sum(verdicts)} of {len(verdicts)} pass")
''',
    'real_youtube.py': r'''"""One video of YouTube three times, through the child of the source, each in a new folder: with
nothing in it, with <id>.webm of other bytes that another process holds, and with <id>.webm.part
of other bytes. Passes when the files are equal, each decodes to its end, and the held file is
as it was. It prints no address and no visitor. The child has a temp and a cache folder of its
own, so it touches nothing of an installed app.

    python real_youtube.py <tree> <ffmpeg.exe> <video id> [--only-part <sha256>] [--pause 60]
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

asked = argparse.ArgumentParser()
asked.add_argument("tree", type=Path)
asked.add_argument("ffmpeg", type=Path)
asked.add_argument("video")
asked.add_argument("--only-part", metavar="SHA256", help="on the base: this case alone, against the file of the head")
asked.add_argument("--pause", type=float, default=60)
asked.add_argument("--refused", type=float, default=1800, help="the wait after a not a bot, once")
given = asked.parse_args()
ffmpeg = str(given.ffmpeg.resolve())


def download(folder):
    path = os.pathsep.join(filter(None, [str(given.tree.resolve() / "src"), os.environ.get("PYTHONPATH")]))
    with tempfile.TemporaryDirectory(prefix="other-site-", ignore_cleanup_errors=True) as own:
        apart = dict.fromkeys(("TMP", "TEMP", "TMPDIR", "XDG_CACHE_HOME"), own)
        child = subprocess.run(
            [sys.executable, "-m", "ritmelli.app", "--source", "youtube"],
            input=json.dumps({"id": 1, "op": "download", "target": given.video, "folder": str(folder)}) + "\n",
            capture_output=True, text=True, encoding="utf-8", timeout=600, env=os.environ | {"PYTHONPATH": path} | apart,
        )
    said = [each for each in map(json.loads, child.stdout.splitlines()) if "progress" not in each]
    return said[-1] if said else {"error": f"the child quit with {child.returncode}"}


def other_sound():
    """A minute of another sound, which no video has."""
    made = io.BytesIO()
    with wave.open(made, "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", None))
        out.writeframes(b"B" * 960000)
    return made.getvalue()


def case(name, plant=None, held=False):
    with tempfile.TemporaryDirectory(prefix="other-site-", ignore_cleanup_errors=True) as made:
        old, deck, lock = Path(made) / f"{given.video}{plant or ''}", None, ""
        if plant:
            old.write_bytes(other_sound()[: 65536 if plant.endswith(".part") else None])
        if held:
            deck = subprocess.Popen(
                [ffmpeg, "-nostdin", "-v", "error", "-i", str(old), "-f", "f32le", "-ac", "2", "-ar", "48000", "-"],
                stdout=subprocess.PIPE,
            )
            deck.stdout.read(4096)
            try:
                old.rename(old.with_name("moved"))
                old.with_name("moved").rename(old)
                lock = ", not locked" if sys.platform == "win32" else ""
            except PermissionError:
                lock = ", locked"
        said = download(made)
        if "not a bot" in said.get("error", ""):
            print(f"{name}: not a bot, once more in {given.refused:g} s", flush=True)
            time.sleep(given.refused)
            said = download(made)
        kept = ""
        if held:
            whole = deck.poll() is None and old.exists() and old.read_bytes() == other_sound()
            kept = f", the held file {'as it was' if whole else 'CHANGED'}{lock}"
            deck.kill()
            deck.wait()
        if "error" in said:
            print(f"{name}: failed: {re.sub(r'https?://[^ ]+', '<link>', said['error'])}{kept}", flush=True)
            return None
        file = Path(made) / said["result"]["file"]
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        played = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(file), "-f", "null", "-"], capture_output=True)
        decodes = played.returncode == 0 and not played.stderr
        print(f"{name}: {file.name}, {file.stat().st_size} bytes, sha256 {digest}, decodes to its end {decodes}{kept}", flush=True)
        right = decodes and "CHANGED" not in kept and "not locked" not in kept
        return digest if right and file.suffix == ".webm" else None


if given.only_part:
    found = [given.only_part, case("an old .part", ".webm.part")]
else:
    found = []
    for name, plant, held in (("a new folder", None, False), ("an old file, held", ".webm", True), ("an old .part", ".webm.part", False)):
        if found:
            time.sleep(given.pause)
        found.append(case(name, plant, held))
right = None not in found and len(set(found)) == 1
print("PASS: the files are equal" if right else "FAIL: a file differs, does not decode, is no .webm or did not come")
sys.exit(not right)
''',
    'windows_run.py': r'''"""On Windows, from the root of a clone: python windows_run.py <base> <head>, two commits. It
puts both trees and a third one, the base with overwrites and no resume, in a new folder, starts
the scratch server and runs windows.py, and then real_youtube.py against the same server."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import certifi

kit, (base, head) = Path(__file__).resolve().parent, sys.argv[1:]
FFMPEG = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"
HOSTS = "DNS:*.youtube.com,DNS:youtube.com,DNS:youtu.be,DNS:*.bitchute.com,DNS:*.googlevideo.com"
OLD, MORE = '        "noplaylist": True,\n', '        "overwrites": True,\n        "continuedl": False,\n'

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    place = Path(made)

    def tree(name, commit):
        subprocess.run(["git", "archive", "--format=zip", "-o", str(place / f"{name}.zip"), commit, "src"], check=True)
        zipfile.ZipFile(place / f"{name}.zip").extractall(place / name)
        return place / name

    def run(*args):
        print("\n$ python", *(str(arg).replace(made, "<folder>").replace(str(kit), "$K") for arg in args), flush=True)
        done = subprocess.run([sys.executable, *map(str, args)], env=env, capture_output=True, text=True, encoding="utf-8")
        print((done.stdout + done.stderr[-3000:]).replace(made, "<folder>"), "exit", done.returncode, flush=True)
        return done.stdout

    before, after, options = tree("base", base), tree("head", head), tree("options", base)
    code = options / "src/ritmelli/sources/youtube/download.py"
    assert code.read_text("utf-8").count(OLD) == 1
    code.write_text(code.read_text("utf-8").replace(OLD, OLD + MORE), "utf-8")
    ffmpeg = place / "ffmpeg.exe"
    ffmpeg.write_bytes(urllib.request.urlopen(FFMPEG, timeout=60).read())
    assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA
    key, cert, bundle = place / "k.pem", place / "c.pem", place / "bundle.pem"
    asked = ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert)]
    asked += ["-days", "2", "-subj", "/CN=scratch", "-addext", f"subjectAltName={HOSTS}"]
    of_git = Path(shutil.which("git")).parents[1] / "usr/bin/openssl.exe"
    for program in ("openssl", str(of_git)):
        if shutil.which(program) and not cert.exists():
            subprocess.run([program, *asked], capture_output=True)
    bundle.write_bytes(Path(certifi.where()).read_bytes() + b"\n" + cert.read_bytes())
    env = os.environ | {"SCRATCH_WAVE": "1", "PYTHONUTF8": "1", "XDG_CACHE_HOME": str(place / "cache")}
    log = (place / "seen.txt").open("w")
    server = subprocess.Popen([sys.executable, str(kit / "server.py"), str(cert), str(key)], stdout=subprocess.PIPE, stderr=log, env=env, text=True)
    env |= {"SCRATCH_PORT": server.stdout.readline().strip(), "SCRATCH_BUNDLE": str(bundle), "PYTHONPATH": str(kit / "site")}
    try:
        print(sys.getwindowsversion(), sys.version)
        run(kit / "windows.py", ffmpeg, before, after, f"{before}={after}", options)
        digest = run(kit / "real_youtube.py", after, ffmpeg, "webm0000001", "--pause", "0").partition("sha256 ")[2][:64]
        run(kit / "real_youtube.py", before, ffmpeg, "webm0000001", "--pause", "0", "--only-part", digest)
    finally:
        server.kill()
        server.wait()
        log.close()
''',
    'site/sitecustomize.py': r'''"""Every host that is not this machine is the scratch server, and its certificate is trusted.
So the real yt-dlp runs with no other network."""
import os
import socket

if port := os.environ.get("SCRATCH_PORT"):
    real = socket.getaddrinfo

    def found(host, asked, *args, **more):
        if host in (None, "", "127.0.0.1", "localhost", "::1", "0.0.0.0"):
            return real(host, asked, *args, **more)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", int(port)))]

    socket.getaddrinfo = found
    import certifi

    certifi.where = lambda: os.environ["SCRATCH_BUNDLE"]
''',
}


@pytest.mark.skipif(sys.platform != "win32", reason="it measures how Windows holds a file")
@pytest.mark.timeout(480)
def test_measure(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    for name, text in FILES.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, "utf-8")
    with capfd.disabled():
        subprocess.run([sys.executable, str(tmp_path / "windows_run.py"), "HEAD^1", "HEAD"], check=True)
