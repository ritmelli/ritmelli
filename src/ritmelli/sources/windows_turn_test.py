"""A measure on Windows, on a scratch branch that is closed with no merge."""

import os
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
import time
from collections import Counter
from pathlib import Path

from ritmelli.ports.ffmpeg.run import decoder

ID, HELD = "UGlrF9o9b-Q", "import sys; f = open(sys.argv[1], 'ab'); print(1, flush=True); sys.stdin.read()"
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
    """The empty .turn stays in the folder, for the next download."""
    return sorted(each.name for each in folder.iterdir() if each.name != ".turn")


def letters(data):
    return dict(Counter(map(chr, data[44:])).most_common(3))


def judge(before, after, case, old, holder, files=2):
    was, holds = old.read_bytes(), holder(old)
    lock = locked(old)
    said = ask(after, ID, old.parent)
    there = old.exists() and old.read_bytes() == was and holds.alive()
    holds.close()
    answer = said.get("result", {}).get("file")
    heard = letters((old.parent / answer).read_bytes()) if answer else said.get("error")
    right = (lock or sys.platform != "win32") and there and heard == {"Y": 600000}
    right = right and len(names(old.parent)) == files
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {Path(before).name} then {Path(after).name}, {case}: held {lock}, the held file whole {there}, answer {answer} {heard}, folder {names(old.parent)}", flush=True)


for number, trees in enumerate(sys.argv[2:]):
    before, _, after = trees.partition("=")
    before, after = before or after, after or before
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        def folder(name):
            (Path(made) / name).mkdir()
            return Path(made) / name

        def old(name, file, target=f"https://www.bitchute.com/video/{ID}/"):
            """A file an older version left: the bytes of the other site, or of the target."""
            other = folder(name + "0")
            whole = other / ask(before, target, other)["result"]["file"]
            there = folder(name) / file
            there.write_bytes(whole.read_bytes()[: 200000 if file.endswith(".part") else None])
            return there

        a = folder("a")
        judge(before, after, "A the BitChute file the deck plays, then the YouTube video", a / ask(before, f"https://www.bitchute.com/video/{ID}/", a)["result"]["file"], Deck)
        judge(before, after, "D an old file of the same name on the deck", old("d", f"{ID}.mp4"), Deck)
        judge(before, after, "E an old .part another process holds", old("e", f"{ID}.mp4.part"), Writer)
        j = folder("j")
        judge(before, after, "J the YouTube file the deck plays, saved again", j / ask(before, ID, j)["result"]["file"], Deck, 1)
        judge(before, after, "S the YouTube file on ~2 the deck plays, saved again with the first name free", old("s", f"{ID}~2.mp4", ID), Deck, 1)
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
as it was. It prints no address and no visitor. The child has a temp and a cache folder of its
own, so it touches nothing of an installed app. It ends with 0 for PASS and 1 for FAIL, and with 2
when --only-part got no file, which says nothing of the defect.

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
        right = decodes and "CHANGED" not in kept and "not locked" not in kept
        return digest if right and file.suffix == ".webm" else f"wrong {digest}"


if given.only_part:
    found = [given.only_part, case("an old .part", ".webm.part")]
else:
    found = []
    for name, plant, held in (("a new folder", None, False), ("an old file, held", ".webm", True), ("an old .part", ".webm.part", False)):
        if found:
            time.sleep(given.pause)
        found.append(case(name, plant, held))
if given.only_part and not found[1]:
    print("NO FILE: nothing came, so this run does not count")
    sys.exit(2)
right = len(set(found)) == 1 and len(found[0]) == 64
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
        run(kit / "orders.py", after)
        digest = run(kit / "real_youtube.py", after, ffmpeg, "webm0000001", "--pause", "0").partition("sha256 ")[2][:64]
        run(kit / "real_youtube.py", before, ffmpeg, "webm0000001", "--pause", "0", "--only-part", digest)
    finally:
        server.kill()
        server.wait()
        log.close()
''',
    'orders.py': r'''"""Two downloads of one song in every order that can lose a file: python orders.py <tree>...
Each download is a process of its own, with the real yt-dlp and a sound from 127.0.0.1. The
extractors of YouTube and BitChute answer here, with the same bytes. A case passes when each
name a download gave is a whole file of the folder, and there are as many as the case says."""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ID, SOUND = "UGlrF9o9b-Q", b"Y" * 60000
WATCH, LIVE = f"https://www.youtube.com/watch?v={ID}", f"https://www.youtube.com/live/{ID}"
CHUTE = f"https://www.bitchute.com/video/{ID}/"
together = threading.Barrier(2)
verdicts = []


def child(site, link, folder, stop):
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor.bitchute import BitChuteIE
    from yt_dlp.extractor.youtube import YoutubeIE
    from yt_dlp.utils import PostProcessingError

    from ritmelli.sources.youtube.download import download

    ext, touch, post_process = "m4a" if stop == "mark" else "webm", Path.touch, YoutubeDL.post_process
    kind = "together" if stop == "together" else "sound"

    def paused():
        """Until the other one ends. By time too, because it can wait for this one."""
        print("paused", flush=True)
        waits = threading.Thread(target=os.read, args=(0, 1), daemon=True)
        waits.start()
        waits.join(5)

    def before_the_mark(mark, *args, **more):
        paused()
        touch(mark, *args, **more)

    def fails(self, *args):
        paused()
        raise PostProcessingError("the last step failed")

    def progress(_):
        if stop == "mark":
            raise BrokenPipeError("the app closed")

    for site_of in (YoutubeIE, BitChuteIE):
        site_of._real_extract = lambda self, _: {"id": ID, "title": self.ie_key(), "url": f"{site}/{kind}.{ext}", "ext": ext}
    if stop == "mark":
        Path.touch = before_the_mark
    if stop == "last step":
        YoutubeDL.post_process = fails
    try:
        print(download(link, Path(folder), progress)["file"])
    except Exception as error:
        print("failed:", str(error).splitlines()[0][-60:])


class Sound(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if "together" in self.path:
            together.wait(20)
        self.send_response(200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Content-Length", str(len(SOUND)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(SOUND)

    do_HEAD = do_GET


def start(tree, link, folder, stop="no"):
    env = os.environ | {"PYTHONPATH": str(Path(tree).resolve() / "src")}
    asked = [sys.executable, __file__, "--child", site, link, str(folder), stop]
    return subprocess.Popen(asked, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def ended(download):
    return download.communicate("\n", timeout=60)[0].splitlines()[-1]


def judge(tree, case, folder, files, *said):
    there = {each.name: each.stat().st_size for each in sorted(folder.iterdir())}
    whole = [name for name in there if there[name] == len(SOUND)]
    right = len(whole) == files and all(each.startswith("failed") or each in whole for each in said)
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {Path(tree).name}, {case}: said {list(said)}, folder {there}", flush=True)


def cases(tree, new):
    for stop in ("mark", "last step"):
        first = start(tree, WATCH, folder := new(), stop)
        assert first.stdout.readline() == "paused\n"
        second = ended(start(tree, LIVE, folder))
        judge(tree, f"one paused before the {stop}, another ends, and the first fails", folder, 1, ended(first), second)
    for number in range(5):
        both = [start(tree, link, folder := new() if link == WATCH else folder, "together") for link in (WATCH, LIVE)]
        judge(tree, f"two answers let go together, {number + 1}", folder, 1, *map(ended, both))
    for other in (CHUTE, f"{site}/{ID}.webm"):
        for links in ((other, WATCH), (WATCH, other)):
            folder = new()
            judge(tree, f"the same bytes from {' then '.join(each.replace(site, '<site>') for each in links)}", folder, 2, *(ended(start(tree, link, folder)) for link in links))
    first = start(tree, WATCH, folder := new(), "mark")
    first.stdout.readline()
    second = start(tree, LIVE, folder)
    time.sleep(1)
    first.kill()
    judge(tree, "one killed as it makes the mark, while another waits", folder, 1, ended(second))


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
    'stress.py': r'''"""Many downloads of one video at once, some of which fail at a random step."""
import http.server, json, os, random, subprocess, sys, tempfile, threading, time
from pathlib import Path
ID, SOUND = "UGlrF9o9b-Q", b"Y" * 600000
def child(site, folder, how, seed):
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor.youtube import YoutubeIE
    from yt_dlp.utils import PostProcessingError
    from ritmelli.sources.youtube.download import download
    ext = random.Random(seed).choice(("webm", "m4a"))
    YoutubeIE._real_extract = lambda self, _: {"id": ID, "title": "x", "url": f"{site}/a.{ext}", "ext": ext}
    post = YoutubeDL.post_process
    def last(self, *a):
        time.sleep(random.random() / 20)
        if how == "last": raise PostProcessingError("the last step failed")
        return post(self, *a)
    YoutubeDL.post_process = last
    def progress(done):
        if how == "cut" and done > random.random(): raise BrokenPipeError("closed")
    print("ready", flush=True); sys.stdin.readline()
    for _ in range(6):
        try: print("ok", download(ID, Path(folder), progress)["file"], flush=True)
        except Exception as e: print("failed", type(e).__name__, str(e).splitlines()[0][-50:], flush=True)
class Sound(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "video/webm"); self.send_header("Content-Length", str(len(SOUND))); self.end_headers()
        try: self.wfile.write(SOUND)
        except OSError: pass
if sys.argv[1] == "--child":
    child(*sys.argv[2:]); sys.exit()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sound)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}"
env = os.environ | {"PYTHONPATH": str(Path(sys.argv[1]).resolve() / "src")}
bad = 0
for round_ in range(int(sys.argv[2])):
    with tempfile.TemporaryDirectory() as folder:
        hows = ["ok", "ok", "ok", "cut", "cut", "last", "last", "ok"]
        kids = [subprocess.Popen([sys.executable, __file__, "--child", site, folder, how, str(i + round_)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for i, how in enumerate(hows)]
        for kid in kids: kid.stdout.readline()
        for kid in kids: kid.stdin.write("\n"); kid.stdin.flush()
        said = [line for kid in kids for line in kid.communicate()[0].splitlines()]
        there = {e.name: e.stat().st_size for e in Path(folder).iterdir()}
        names = {line.split()[1] for line in said if line.startswith("ok")}
        whole = [n for n in there if there[n] == len(SOUND)]
        odd = {line for line in said if line.startswith("failed") and "last step" not in line and "closed" not in line}
        right = names <= set(whole) and len(whole) == 1 and set(there) == {".turn", *whole} and not odd
        bad += not right
        print("ok " if right else "BAD", round_, "said", sorted(names), "of", len(said), "folder", there, "odd", odd, flush=True)
print("bad rounds", bad)
sys.exit(bool(bad))
''',
    'turn.py': r'''"""The turn of a folder between real processes: python turn.py <ffmpeg of the deck> <tree>. One holds
it and another waits, until the first lets go or dies. Then the same with a file of the folder held by
the ffmpeg of the deck, and with a real download that waits. It ends with the size of each file."""
import contextlib
import http.server
import io
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from ritmelli.ports.ffmpeg.run import decoder
from ritmelli.ports.process.child import terminate

ID = "UGlrF9o9b-Q"
HOLDS = """import os, pathlib, sys
from ritmelli.sources.youtube.download import turn
print(os.getpid(), flush=True)
sys.stdin.readline()
with turn(pathlib.Path(sys.argv[1])):
    print("has the turn", flush=True)
    sys.stdin.readline()"""
DOWNLOADS = """import os, pathlib, sys
from yt_dlp.extractor.youtube import YoutubeIE
from ritmelli.sources.youtube.download import download
YoutubeIE._real_extract = lambda self, _: {"id": sys.argv[3], "title": "x", "url": sys.argv[2], "ext": "webm"}
print(os.getpid(), flush=True)
sys.stdin.readline()
print("answers " + download(sys.argv[3], pathlib.Path(sys.argv[1]), lambda _: None)["file"], flush=True)"""
ffmpeg, tree = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
verdicts = []


def sound():
    made = io.BytesIO()
    with wave.open(made, "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", None))
        out.writeframes(b"Y" * 600000)
    return made.getvalue()


SOUND = sound()


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Content-Length", str(len(SOUND)))
        self.end_headers()
        self.wfile.write(SOUND)


class Process:
    """It says the pid of the process that runs the code, which is not the one a venv starts."""

    def __init__(self, code, *args):
        env = os.environ | {"PYTHONPATH": str(tree / "src")}
        self.opened = subprocess.Popen([sys.executable, "-c", code, *map(str, args)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.lines = queue.Queue()
        threading.Thread(target=self.listen, daemon=True).start()
        self.pid = int(self.hears(60)[1])

    def listen(self):
        for line in self.opened.stdout:
            self.lines.put((time.perf_counter(), line.strip()))

    def hears(self, seconds):
        return self.lines.get(timeout=seconds)

    def silent(self, seconds):
        try:
            return not self.hears(seconds)
        except queue.Empty:
            return True

    def go(self):
        self.opened.stdin.write("\n")
        self.opened.stdin.flush()

    def end(self):
        with contextlib.suppress(OSError):
            self.go()
            self.opened.stdin.close()
        self.opened.wait(60)


def sizes(folder):
    return {each.name: each.stat().st_size for each in sorted(folder.iterdir())}


def judge(right, said):
    verdicts.append(right)
    print("PASS" if right else "FAIL", said, flush=True)


def case(where, folder, how, waiter=HOLDS, *more):
    first, second = Process(HOLDS, folder), Process(waiter, folder, *more)
    first.go()
    _, has = first.hears(20)
    second.go()
    waited = second.silent(3)
    held = sizes(folder)
    start = time.perf_counter()
    if how == "is killed":
        terminate(first.pid)
    else:
        first.go()
    at, said = second.hears(30)
    second.end()
    first.opened.wait(30)
    third = Process(HOLDS, folder)
    asked = time.perf_counter()
    third.go()
    free, _ = third.hears(20)
    third.end()
    right = waited and has == "has the turn" and at - start < 5 and free - asked < 5
    judge(right, f"{where}, the first {how}: the first '{has}', the second waits 3 s {waited}, then '{said}' {at - start:.3f} s after; the first ended with {first.opened.returncode}; a third one alone has it in {free - asked:.3f} s; the folder while held {held}, at the end {sizes(folder)}")
    return said


def alone(folder):
    """The one with the turn is killed, and nobody waits: what it leaves, and the next one."""
    first, second = Process(HOLDS, folder), Process(HOLDS, folder)
    first.go()
    _, has = first.hears(20)
    terminate(first.pid)
    first.opened.wait(30)
    left, start = sizes(folder), time.perf_counter()
    second.go()
    at, said = second.hears(30)
    second.end()
    judge(has == said == "has the turn" and at - start < 5, f"killed with the turn and nobody waiting: the folder is left with {left}, the next one '{said}' in {at - start:.3f} s, and the folder ends with {sizes(folder)}")


def locked(file):
    aside = file.with_name("moved")
    try:
        file.rename(aside)
    except PermissionError:
        return True
    aside.rename(file)
    return False


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}/a.webm"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    empty, used = Path(made) / "empty", Path(made) / "used"
    empty.mkdir()
    used.mkdir()
    for how in ("lets go", "is killed"):
        case("a folder with nothing", empty, how)
    alone(empty)
    song = used / f"{ID}.webm"
    song.write_bytes(SOUND)
    deck = decoder(ffmpeg)(str(song), 0.0)
    assert deck.read(1000) is not None
    lock = locked(song)
    print(f"the deck holds {song.name}, and the system refuses to rename it: {lock}", flush=True)
    for how in ("lets go", "is killed"):
        case("a file of the folder on the deck", used, how)
    alone(used)
    for how in ("lets go", "is killed"):
        said = case("a file of the folder on the deck, and the second is a download of the same video", used, how, DOWNLOADS, site, ID)
        judge(said == f"answers {ID}.webm" and set(sizes(used)) == {".turn", song.name}, f"the download {said}, and the folder has one copy")
    alive = deck._child.wait(0) is None
    judge(alive and song.read_bytes() == SOUND, f"the deck still plays {alive}, and its file is whole {song.read_bytes() == SOUND}")
    deck.close()
    judge(all((each / ".turn").stat().st_size == 0 for each in (empty, used)), f"the file of the turn after it all: {[sizes(each) for each in (empty, used)]}")
print(f"{sum(verdicts)} of {len(verdicts)} pass")
sys.exit(not all(verdicts))
''',
    'capitals.py': r'''"""Two videos whose ids differ only in capitals: python capitals.py <tree>... Each download is a
process of its own, with the real yt-dlp and a sound from 127.0.0.1. A case passes when each video has
a file of its own, whole, with its own bytes."""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

BIG, SMALL = "UGlrF9o9b-Q", "UGlrF9o9b-q"
together = threading.Barrier(2)
verdicts = []


def child(site, video, folder):
    from yt_dlp.extractor.youtube import YoutubeIE

    from ritmelli.sources.youtube.download import download

    YoutubeIE._real_extract = lambda self, _: {"id": video, "title": "x", "url": f"{site}/{video}.webm", "ext": "webm"}
    try:
        print(download(video, Path(folder), lambda _: None)["file"])
    except Exception as error:
        print("failed:", str(error).splitlines()[0][-80:])


def sound(kind, video):
    return (b"Y" if kind == "same" or video == BIG else b"y") * 60000


class Sound(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        _, kind, when, name = self.path.split("/")
        if when == "together":
            together.wait(20)
        data = sound(kind, name.removesuffix(".webm"))
        self.send_response(200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start(tree, kind, when, video, folder):
    env = os.environ | {"PYTHONPATH": str(Path(tree).resolve() / "src")}
    return subprocess.Popen([sys.executable, __file__, "--child", f"{site}/{kind}/{when}", video, str(folder)], env=env, stdout=subprocess.PIPE, text=True)


def judge(tree, case, kind, folder, said):
    there = {each.name: each.read_bytes() for each in sorted(folder.iterdir())}
    own = all(there.get(said[video]) == sound(kind, video) for video in said)
    files = [name for name in there if name.endswith(".webm")]
    right = own and len(set(said.values())) == 2 and len(files) == 2
    verdicts.append(right)
    print(f"{'PASS' if right else 'FAIL'} {Path(tree).name}, {case}, {kind} bytes: said {said}, folder { {name: len(data) for name, data in there.items()} }", flush=True)


if sys.argv[1] == "--child":
    child(*sys.argv[2:])
    sys.exit()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sound)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}"
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
    for tree in sys.argv[1:]:
        for kind in ("same", "other"):
            for order in ((SMALL, BIG), (BIG, SMALL)):
                folder = Path(tempfile.mkdtemp(dir=made))
                said = {video: start(tree, kind, "alone", video, folder).communicate(timeout=60)[0].strip() for video in order}
                judge(tree, " then ".join(order), kind, folder, said)
            folder = Path(tempfile.mkdtemp(dir=made))
            both = {video: start(tree, kind, "together", video, folder) for video in (BIG, SMALL)}
            judge(tree, "both at once", kind, folder, {video: each.communicate(timeout=60)[0].strip() for video, each in both.items()})
print(f"{sum(verdicts)} of {len(verdicts)} pass")
sys.exit(not all(verdicts))
''',
    'measure.py': '"""From the root of a clone: python measure.py <base> <held> <new>, three commits."""\nimport hashlib\nimport shutil\nimport subprocess\nimport sys\nimport tempfile\nimport time\nimport urllib.request\nimport zipfile\nfrom concurrent.futures import ThreadPoolExecutor\nfrom pathlib import Path\n\nkit, (base, held, new) = Path(__file__).resolve().parent, sys.argv[1:]\nFFMPEG = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"\nSHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"\nWINDOWS = sys.platform == "win32"\nPAUSE = "        waits.join(5)\\n"\nLONGER = \'\'\'        turns = hasattr(sys.modules["ritmelli.sources.youtube.download"], "turn")\n        start = time.monotonic()\n        waits.join(5 if stop == "mark" and turns else 30)\n        why = "by time, with the other one still waiting" if waits.is_alive() else "after the other one ended"\n        print(f"     the first one went on {why}, in {time.monotonic() - start:.1f} s", file=sys.stderr, flush=True)\n\'\'\'\nwrong = []\n\nwith tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:\n    place = Path(made)\n\n    def tree(name, commit):\n        subprocess.run(["git", "archive", "--format=zip", "-o", str(place / f"{name}.zip"), commit, "src"], check=True)\n        zipfile.ZipFile(place / f"{name}.zip").extractall(place / name)\n        return place / name\n\n    def run(expected, name, *args):\n        shown = " ".join(str(arg).replace(made, "<folder>").replace(str(kit), "$K") for arg in (name, *args))\n        start = time.monotonic()\n        done = subprocess.run([sys.executable, str(kit / name), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")\n        said = done.stdout.replace(made, "<folder>").replace(str(kit), "$K").rstrip()\n        text = f"\\n##### python {shown}\\n{said}\\n##### exit {done.returncode}, expected {expected}, {time.monotonic() - start:.0f} s"\n        if done.returncode != expected:\n            wrong.append(shown)\n        return text\n\n    before, after = tree("held-950b960d", held), tree("new", new)\n    print(sys.version, "| base", base, "| held", held, "| new", new, flush=True)\n    longer = (kit / "orders.py").read_text("utf-8")\n    assert longer.count(PAUSE) == 1\n    (kit / "orders_longer.py").write_text(longer.replace(PAUSE, LONGER), "utf-8")\n    if WINDOWS:\n        ffmpeg = place / "ffmpeg.exe"\n        ffmpeg.write_bytes(urllib.request.urlopen(FFMPEG, timeout=60).read())\n        assert hashlib.sha256(ffmpeg.read_bytes()).hexdigest() == SHA\n    else:\n        ffmpeg = Path(shutil.which("ffmpeg"))\n    print(run(0, "turn.py", ffmpeg, after), flush=True)\n\n    def orders():\n        yield run(1, "orders_longer.py", before)\n        yield run(0, "orders_longer.py", after)\n        yield run(1 if WINDOWS else 0, "capitals.py", before)\n        yield run(0, "capitals.py", after)\n        yield run(0, "stress.py", after, "6")\n\n    with ThreadPoolExecutor() as pool:\n        card = pool.submit(run, 0, "windows_run.py", base, new) if WINDOWS else None\n        for text in orders():\n            print(text, flush=True)\n        if card:\n            print(card.result(), flush=True)\nprint("\\nAS EXPECTED" if not wrong else f"\\nNOT AS EXPECTED: {wrong}", flush=True)\nsys.exit(bool(wrong))\n',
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
BASE = "1166ea6d93c6686ff9226dc3c7bac01c511110dd"
HELD = "950b960d2a23fa11c9086cbd9988c15d216622a7"
NEW = "7b96952c388bb35249945d286d39bdd2974872b4"


@pytest.mark.skipif(os.environ.get("GITHUB_JOB") != "pytest", reason="only the Windows pytest job measures")
@pytest.mark.timeout(440)
def test_measure(tmp_path: Path, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHONUTF8", "1")
    for name, text in FILES.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, "utf-8")
    with capfd.disabled():
        print(flush=True)
        if sys.platform == "win32":
            subprocess.run(["git", "fetch", "--quiet", "--depth=1", "origin", BASE, HELD, NEW], check=True)
        done = subprocess.run([sys.executable, str(tmp_path / "measure.py"), BASE, HELD, NEW])
    assert done.returncode == 0
