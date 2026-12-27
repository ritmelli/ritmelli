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
        """The first third and then the end of the connection, or all of it one bit at a time."""
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(whole)))
        self.end_headers()
        for at in range(0, len(whole) if pause else len(whole) // 3, 2000):
            self.wfile.write(whole[at : at + 2000])
            self.wfile.flush()
            time.sleep(pause)
        self.close_connection = not pause

    def media(self, letter, video):
        whole = body(letter)
        if self.command == "GET":
            asked[letter, video] += 1
            if letter == b"B" and video.startswith("trickle"):
                return self.cut(whole, 0.5)
            if letter == b"Y" and video.startswith("slow") and asked[letter, video] == 1:
                return self.cut(whole, 0.2)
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
            video, part = link.path.split("/")[3], int(name)
            part = body(b"Y")[part * SIZE // 3 : (part + 1) * SIZE // 3]
            asked["part", video] += 1
            if video.startswith("trick") and asked["part", video] == 2:
                return self.cut(part, 0.5)
            self.answer(part, "video/mp2t")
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
        if video.startswith("nobot") and (not known or "ever" in video):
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
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from ritmelli.ports.ffmpeg.run import decoder

ID, HELD = "UGlrF9o9b-Q", "import sys; f = open(sys.argv[1], 'ab'); print(1, flush=True); sys.stdin.read()"
OWN = re.compile(r"[A-Za-z0-9_-]{11}~[0-9a-f]{16}\.mp4")
ffmpeg = Path(sys.argv[1]).resolve()
verdicts = []


def child(tree, target, folder):
    path = os.pathsep.join([str(Path(tree).resolve() / "src"), os.environ["PYTHONPATH"]])
    started = subprocess.Popen(
        [sys.executable, "-m", "ritmelli.app", "--source", "youtube"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", env=os.environ | {"PYTHONPATH": path},
    )
    started.stdin.write(json.dumps({"id": 1, "op": "download", "target": target, "folder": str(folder)}) + "\n")
    started.stdin.flush()
    return started


def ask(tree, target, folder):
    said, _ = child(tree, target, folder).communicate(timeout=90)
    return [each for each in map(json.loads, said.splitlines()) if "progress" not in each][-1]


def closed(tree, target, folder):
    """The app closes in the middle of a song in parts: nobody reads the child any more."""
    started = child(tree, target, folder)
    while not [*folder.glob("*-Frag2.part")]:
        time.sleep(0.05)
    started.stdout.close()
    started.stdin.close()
    started.stderr.read()
    started.wait(60)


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


def names(folder):
    return sorted(each.name for each in folder.iterdir())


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
    right = right and len(names(old.parent)) == 2 and bool(OWN.fullmatch(answer))
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, {case}: held {lock}, the held file whole {there}, answer {answer} {heard}, folder {names(old.parent)}", flush=True)


for number, trees in enumerate(sys.argv[2:]):
    before, _, after = trees.partition("=")
    before, after = before or after, after or before
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        def folder(name):
            (Path(made) / name).mkdir()
            return Path(made) / name

        def old(name, file):
            """A file an older version left, with the bytes of the other site."""
            other = folder(name + "0")
            whole = other / ask(before, f"https://www.bitchute.com/video/{ID}/", other)["result"]["file"]
            there = folder(name) / file
            there.write_bytes(whole.read_bytes()[: 200000 if file.endswith(".part") else None])
            return there

        a = folder("a")
        judge(before, after, "A the BitChute file the deck plays, then the YouTube video", a / ask(before, f"https://www.bitchute.com/video/{ID}/", a)["result"]["file"], Deck)
        judge(before, after, "D an old file of the same name on the deck", old("d", f"{ID}.mp4"), Deck)
        judge(before, after, "E an old .part another process holds", old("e", f"{ID}.mp4.part"), Writer)
        k, video = folder("k"), f"cut1abcdef{number}"
        said = ask(after, video, k)
        left = names(k)
        again = ask(after, video, k)["result"]["file"]
        right = "error" in said and not left and letters((k / again).read_bytes()) == {"Y": 600000}
        verdicts.append(right)
        print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, K a YouTube download that drops leaves no .part, and the next one is whole: {said.get('error')}, left {left}, then {again} {letters((k / again).read_bytes())}", flush=True)
        r, video = folder("r"), f"trickHLS0{number}0"
        closed(after, video, r)
        left = names(r)
        again = ask(after, video, r)["result"]["file"]
        right = letters((r / again).read_bytes()) == {"Y": 600000}
        verdicts.append(right)
        print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, R a YouTube download in parts the close of the app cut, and the next one is whole: left {left}, then {again} {letters((r / again).read_bytes())}", flush=True)
print(f"{sum(verdicts)} of {len(verdicts)} pass")
''',
    'real_youtube.py': r'''"""One video of YouTube three times, through the child of the source, each in a new folder: with
nothing in it, with <id>.webm of other bytes that another process holds, and with <id>.webm.part
of other bytes. Passes when the files are equal, each decodes to its end, and the held file is
as it was. On the head each file has a name of its own, <id>~<16 digits>.webm; on the base, with
--only-part, it is <id>.webm. It prints no address and no visitor. The child has a temp and a cache folder of its
own, so it touches nothing of an installed app. It ends with 0 for PASS and 1 for FAIL, and with 2
when --only-part got no file, or one of another name, which says nothing of the defect.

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
given = asked.parse_args()
ffmpeg = str(given.ffmpeg.resolve())
NAME = re.compile(re.escape(given.video) + ("" if given.only_part else "~[0-9a-f]{16}") + r"\.webm")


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
            print(f"{name}: not a bot, once more in 30 minutes", flush=True)
            time.sleep(1800)
            said = download(made)
        kept = ""
        if held:
            whole = deck.poll() is None and old.exists() and old.read_bytes() == other_sound()
            kept = f", the held file {'as it was' if whole else 'CHANGED'}{lock}"
            deck.kill()
            deck.wait()
        if "error" in said:
            print(f"{name}: failed: {re.sub(r'https?://[^ ]+', '<link>', said['error'])}{kept}", flush=True)
            return ""
        file = Path(made) / said["result"]["file"]
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        played = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(file), "-f", "null", "-"], capture_output=True)
        decodes = played.returncode == 0 and not played.stderr
        print(f"{name}: {file.name}, {file.stat().st_size} bytes, sha256 {digest}, decodes to its end {decodes}{kept}", flush=True)
        if not NAME.fullmatch(file.name):
            print(f"{name}: the name is not the one expected", flush=True)
            return ""
        right = decodes and "CHANGED" not in kept and "not locked" not in kept
        return digest if right else f"wrong {digest}"


if given.only_part:
    found = [given.only_part, case("an old .part", ".webm.part")]
else:
    found = []
    for name, plant, held in (("a new folder", None, False), ("an old file, held", ".webm", True), ("an old .part", ".webm.part", False)):
        if found:
            time.sleep(given.pause)
        found.append(case(name, plant, held))
if given.only_part and not found[1]:
    print("NO FILE: nothing came, or not from the base, so this run does not count")
    sys.exit(2)
right = len(set(found)) == 1 and len(found[0]) == 64
print("PASS: the files are equal" if right else "FAIL: a file differs, does not decode, has another name or did not come")
sys.exit(not right)
''',
    'windows_run.py': r'''"""On Windows, from the root of a clone: python windows_run.py <base> <head>, two commits. It
puts both trees in a new folder, starts the scratch server and runs windows.py, orders.py, and then
real_youtube.py against the same server."""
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

    before, after = tree("base", base), tree("head", head)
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
        run(kit / "windows.py", ffmpeg, before, after, f"{before}={after}")
        run(kit / "held.py", ffmpeg, before, after)
        run(kit / "orders.py", before)
        run(kit / "orders.py", after)
        digest = run(kit / "real_youtube.py", after, ffmpeg, "webm0000001", "--pause", "0").partition("sha256 ")[2][:64]
        run(kit / "real_youtube.py", before, ffmpeg, "webm0000001", "--pause", "0", "--only-part", digest)
    finally:
        server.kill()
        server.wait()
        log.close()
''',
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
    'held.py': r'''"""With what windows.py has, for each tree given after the ffmpeg.exe: E with the old .part on the
deck, and K, a YouTube download that drops, with an old whole file and with an old .part of its name on
the deck. The old bytes are those of the other site."""
from pathlib import Path

shared = Path(__file__).with_name("windows.py").read_text("utf-8")
exec(compile(shared.partition("\nfor number, trees in enumerate")[0], "windows.py", "exec"))

for number, tree in enumerate(sys.argv[2:]):
    name = Path(tree).name
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        for each in ("0", "e", "k0", "k1"):
            (Path(made) / each).mkdir()
        first = Path(made) / "0"
        other = (first / ask(tree, f"https://www.bitchute.com/video/{ID}/", first)["result"]["file"]).read_bytes()
        part = Path(made) / "e" / f"{ID}.mp4.part"
        part.write_bytes(other[:200000])
        judge(tree, tree, "E an old .part on the deck", part, Deck)
        for case, (kind, size) in enumerate(((".mp4", None), (".mp4.part", 200000))):
            video = f"cut1held{number}{case}0"
            old = Path(made) / f"k{case}" / f"{video}{kind}"
            old.write_bytes(other[:size])
            was, holds = old.read_bytes(), Deck(old)
            lock = locked(old)
            dropped = ask(tree, video, old.parent)
            left = names(old.parent)
            again = ask(tree, video, old.parent)
            there = old.exists() and old.read_bytes() == was and holds.alive()
            holds.close()
            answer = again.get("result", {}).get("file")
            heard = letters((old.parent / answer).read_bytes()) if answer else again.get("error")
            right = (lock or sys.platform != "win32") and there and "error" in dropped and left == [old.name]
            right = right and heard == {"Y": 600000} and bool(OWN.fullmatch(answer)) and len(names(old.parent)) == 2
            verdicts.append(right)
            print(f"{'PASS' if right else 'FAIL'} {name}, K with an old {kind} on the deck, a YouTube download drops and is asked again: held {lock}, the held file whole {there}, the first says {dropped.get('error', dropped)}, left {left}, then {answer} {heard}, folder {names(old.parent)}", flush=True)
print(f"{sum(verdicts)} of {len(verdicts)} pass")
''',
}
YOUTUBE = "src/ritmelli/sources/youtube"
MEASURED = sys.platform == "win32" and os.environ.get("GITHUB_JOB") == "pytest"


@pytest.mark.skipif(not MEASURED, reason="it measures how Windows holds a file")
@pytest.mark.timeout(480)
def test_measure(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    for name, text in FILES.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, "utf-8")
    main = tmp_path / "main"
    packed = ["git", "archive", "--format=zip", "HEAD^1"]
    whole = subprocess.run(packed, check=True, capture_output=True).stdout
    zipfile.ZipFile(io.BytesIO(whole)).extractall(main)
    python = [sys.executable, "-u"]
    tests = [*python, "-m", "pytest", "-v", "--durations=12", YOUTUBE]
    of_main = os.environ | {"PYTHONPATH": str(main / "src")}
    asked = [
        ("the commits: main, the head", ["git", "rev-parse", "HEAD^1", "HEAD^2"], None, None),
        ("the folder in each: main, the head", ["git", "rev-parse", f"HEAD^1:{YOUTUBE}", f"HEAD:{YOUTUBE}"], None, None),
        ("windows_run.py HEAD^1 HEAD", [*python, str(tmp_path / "windows_run.py"), "HEAD^1", "HEAD"], None, None),
        ("the tests of the folder, on the head", tests, None, None),
        ("the code of main", [*python, "-c", "import ritmelli; print(ritmelli.__file__ or list(ritmelli.__path__))"], main, of_main),
        ("the tests of the folder, on main", tests, main, of_main),
    ]
    ends = dict[str, int]()
    with capfd.disabled():
        for name, command, folder, env in asked:
            print(f"\n##### {name}", flush=True)
            began = time.monotonic()
            ends[name] = subprocess.run(command, cwd=folder, env=env).returncode
            print(f"##### exit {ends[name]}, {time.monotonic() - began:.0f} s", flush=True)
    assert not any(ends.values()), ends
