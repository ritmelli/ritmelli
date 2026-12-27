"""Throwaway. What still runs 1 s and 8 s after the app ended, on Windows, with the real source process, yt-dlp,
ffmpeg and Edge. Run by itself: python end_programs_test.py --measure"""
import ctypes, hashlib, http.server, os, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.request
from collections import Counter
from pathlib import Path

import pytest

SHIPPED = "https://raw.githubusercontent.com/ritmelli/ritmelli/v0.7.0/instalador/ffmpeg/bin/ffmpeg.exe"
SHA = "ff8374f4d9830ac757ad478fb268c2cb051578ef2d69ffca005667ef1b5c728a"
RUNS = 2


def app(case, url, folder):
    """The app: it starts a detached program, opens the real source process, and closes at a line of its input."""
    from ritmelli.ports.process.run import spawn_detached
    from ritmelli.sources import children

    quiet = Path(sys.executable).with_name("pythonw.exe")
    print("detached", spawn_detached([str(quiet), "-c", "import time; time.sleep(90)"]), flush=True)
    if case == "edge":
        children.argv = lambda name: [sys.executable, __file__, "--source", name]
        kept = children._opened("youtube", time.monotonic())
    else:
        request = {"op": "download", "target": url, "folder": folder}
        children.once("youtube", request, None, lambda _: None, lambda outcome: print("answer", repr(outcome), flush=True))
    sys.stdin.readline()
    children.close()


def source(name):
    """The real source process, with the page that Edge plays changed for one that never answers."""
    from ritmelli.sources import child
    from ritmelli.sources.youtube import attested

    attested.PAGE = os.environ["HANGS"]
    attested.refresh()
    return child.main([name])


def listed():
    from ritmelli.machine.processes import _Entry

    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    handle, entry, found = ctypes.c_void_p(kernel.CreateToolhelp32Snapshot(2, 0)), _Entry(), {}
    entry.dwSize = ctypes.sizeof(_Entry)
    more = kernel.Process32FirstW(handle, ctypes.byref(entry))
    while more:
        found[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile.lower())
        more = kernel.Process32NextW(handle, ctypes.byref(entry))
    kernel.CloseHandle(handle)
    return found


def under(roots, found, apart):
    tree = set(roots)
    while more := {pid for pid, (parent, _) in found.items() if parent in tree and pid not in tree and pid not in apart}:
        tree |= more
    return tree


def told(names): return ", ".join(f"{count} {name}" for name, count in sorted(names.items())) or "nothing"


class Site:
    """A live HLS link, whose list moves one part per second, and a page that never answers."""

    def __init__(self, parts):
        self.asked, self.hung, self.began, self.over, site = [], [], time.time(), threading.Event(), self

        class Live(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_HEAD(self): self.do_GET()
            def do_GET(self):
                if self.path == "/hangs":
                    site.hung.append(self.path); site.over.wait(120); return
                listing = self.path == "/live.m3u8"
                if listing:
                    first = int(time.time() - site.began)
                    body = f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n#EXT-X-MEDIA-SEQUENCE:{first}\n"
                    body = (body + "".join(f"#EXTINF:1.0,\n{n}.ts\n" for n in range(first, first + 4))).encode()
                else:
                    site.asked.append(self.path); body = (parts / self.path[1:]).read_bytes()
                self.send_response(200); self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Type", "application/vnd.apple.mpegurl" if listing else "video/mp2t")
                self.end_headers(); self.command == "HEAD" or self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Live)
        self.server.handle_error = lambda *_: None
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def end(self): self.over.set(); self.server.shutdown(); self.server.server_close()


def once(case, how, parts, programs, label):
    import ritmelli, yt_dlp

    site, folder, before = Site(parts), Path(tempfile.mkdtemp(prefix="end-programs-")), listed()
    paths = [str(Path(ritmelli.__file__).parents[1]), str(Path(yt_dlp.__file__).parents[1])]
    env = os.environ | {"PYTHONPATH": os.pathsep.join(paths), "TMP": str(folder), "TEMP": str(folder),
                        "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}", "HANGS": f"{site.url}/hangs"}
    log = folder / "app.log"
    python = getattr(sys, "_base_executable", sys.executable)
    with log.open("wb") as out:
        opened = subprocess.Popen([python, "-u", __file__, "--app", case, f"{site.url}/live.m3u8", str(folder)], env=env,
                                  stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT)
    seen, detached, tree = site.hung if case == "edge" else site.asked, None, {opened.pid}
    try:
        end = time.time() + 45
        while len(seen) < (1 if case == "edge" else 4) and "answer" not in log.read_text("utf-8", "replace"):
            if time.time() > end or opened.poll() is not None: break
            time.sleep(0.05)
        said = log.read_text("utf-8", "replace")
        detached = int(said.split("detached ")[1].split()[0])
        if len(seen) < (1 if case == "edge" else 4):
            print(f"{label} | NOT REACHED: {len(seen)} read. The app said:\n{said[-1500:]}", flush=True)
            return None
        time.sleep(1)
        apart = {*before, detached}
        found = listed(); tree = under({opened.pid}, found, apart)
        ran = Counter(found[pid][1] for pid in tree if pid in found and pid != opened.pid)
        began = time.monotonic()
        if how == "closed": opened.stdin.write(b"\n"); opened.stdin.close()
        else: opened.kill()
        opened.wait(30); took, parts_read, ended = time.monotonic() - began, len(seen), time.monotonic()
        left, alive = [], []
        for after in (1, 8):
            time.sleep(max(0, ended + after - time.monotonic())); now = listed()
            tree = under(tree, now, apart)
            left.append(Counter(now[pid][1] for pid in tree if pid in now and (pid not in found or found[pid] == now[pid])))
            alive.append(now.get(detached, (0, "ended"))[1])
        more = len(seen) - parts_read
        print(f"{label} | running before: {told(ran)} | the app ended in {took:.2f} s, exit code {opened.returncode} | "
              f"left after 1 s: {told(left[0])} | left after 8 s: {told(left[1])} | "
              f"{'pages asked' if case == 'edge' else 'parts read'} after the end: {more} | "
              f"the detached program after 1 s and 8 s: {alive[0]}, {alive[1]}", flush=True)
        return left, more, alive
    finally:
        for _ in range(5):
            now = listed()
            for pid in {*under(tree, now, set(before)), detached} & {*now}:
                try: os.kill(pid, signal.SIGTERM)
                except OSError: pass
            time.sleep(0.2)
        site.end(); shutil.rmtree(folder, ignore_errors=True)


def measure():
    from ritmelli.ports.process import child
    from ritmelli.sources.youtube import attested

    head = hasattr(child, "WindowsJob")
    name, wrong = "head" if head else "base", []
    print(f"\nchild.py of the {name}, Edge at {attested.edge()}", flush=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        full, shipped, parts = (Path(made, each) for each in ("full", "shipped", "parts"))
        for each in (full, shipped, parts): each.mkdir()
        copy = "import imageio_ffmpeg, shutil, sys; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), sys.argv[1])"
        subprocess.run(["uv", "run", "--no-project", "--with", "imageio-ffmpeg==0.6.0", "python", "-c", copy,
                        str(full / "ffmpeg.exe")], check=True)
        data = urllib.request.urlopen(SHIPPED).read()
        assert hashlib.sha256(data).hexdigest() == SHA
        (shipped / "ffmpeg.exe").write_bytes(data)
        sound = ["-f", "lavfi", "-i", "sine=d=90", "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0"]
        subprocess.run([full / "ffmpeg.exe", "-v", "error", *sound, "-hls_segment_filename", f"{parts}/%d.ts",
                        f"{parts}/all.m3u8"], check=True)
        for which in (shipped, full):
            asked = subprocess.run([which / "ffmpeg.exe", "-hide_banner", "-h", "muxer=mpegts"], capture_output=True, text=True)
            print(f"{which.name} ffmpeg, -h muxer=mpegts: {(asked.stdout + asked.stderr).strip().splitlines()[0]}", flush=True)
        once("live", "closed", parts, shipped, f"{name} | live link, the ffmpeg of the setup | app closed")
        for _ in range(RUNS):
            for how in ("closed", "killed"):
                for case, program in (("live", "ffmpeg.exe"), ("edge", "msedge.exe")):
                    got = once(case, how, parts, full, f"{name} | {case} | app {how}")
                    if got is None: wrong.append((case, how, "not reached")); continue
                    left, more, alive = got
                    if alive != ["pythonw.exe"] * 2: wrong.append((case, how, "the detached program ended"))
                    if head and (any(left) or (case == "live" and more)): wrong.append((case, how, "left"))
                    if not head and how == "closed" and not all(program in each for each in left): wrong.append((case, how, "the base left none"))
    print(f"{name}: {wrong or 'as the card says'}", flush=True)
    return 1 if wrong else 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.timeout(500)
def test_what_still_runs_after_the_app_ended(capfd):
    with capfd.disabled():
        done = subprocess.run([sys.executable, "-u", __file__, "--measure"])
    assert done.returncode == 0


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["--app", *given]: app(*given)
        case ["--source", name]: sys.exit(source(name))
        case ["--measure"]: sys.exit(measure())
