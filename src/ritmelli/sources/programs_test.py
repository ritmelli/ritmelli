"""Throwaway: what goes on after the app ends while a source process runs a program, now and with a job object."""
import concurrent.futures, http.server, os, subprocess, sys, tempfile, threading, time, types
from pathlib import Path

try: import pytest
except ImportError: pytest = None

BASE = getattr(sys, "_base_executable", sys.executable)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def with_job():
    import ctypes, struct
    from ritmelli.ports.process import child as port
    kernel, jobs, plain = ctypes.WinDLL("kernel32", use_last_error=True), {}, port._open
    kernel.CreateJobObjectW.restype = ctypes.c_void_p

    def opened(*given):
        process = plain(*given)
        job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
        limit = struct.pack("<16xI124x", 0x2000)
        assert kernel.SetInformationJobObject(job, 9, limit, len(limit)), ctypes.WinError(ctypes.get_last_error())
        assert kernel.AssignProcessToJobObject(job, ctypes.c_void_p(int(process._handle))), ctypes.WinError(ctypes.get_last_error())
        jobs[process.pid] = job
        return process

    port._open, port.terminate = opened, lambda pid: kernel.TerminateJobObject(jobs[pid], 1)


def app(how, program, python, target, folder):
    if how == "job": with_job()
    from ritmelli.sources import children
    children.argv = lambda _: [python, __file__, "--child"] if program == "edge" else [python, "-m", "ritmelli.app", "--source", "youtube"]
    children.once("youtube", {"op": "download", "target": target, "folder": folder}, None, lambda _: None, lambda said: print(said, flush=True))
    if sys.stdin.readline() == "close\n": children.close()
    else: time.sleep(60)


def child():
    from ritmelli.ports.process.run import run
    from ritmelli.sources import child as real
    source = types.ModuleType("ritmelli.sources.youtube.source")
    source.said = lambda error: (str(error), True)
    source.ANSWERS = {"download": lambda asked, _: run([EDGE, "--headless=new", "--no-first-run", f"--user-data-dir={asked['folder']}", "--remote-debugging-port=0", "about:blank"], 30)}
    sys.modules[source.__name__] = source
    return real.main(["youtube"])


def case(parts, how, program, starter, ending):
    import psutil
    asked, began = [], time.time()

    class Live(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            if self.path == "/live.m3u8":
                first = int(time.time() - began)
                body = f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:1\n#EXT-X-MEDIA-SEQUENCE:{first}\n"
                body = (body + "".join(f"#EXTINF:1.0,\n{n}.ts\n" for n in range(first, first + 4))).encode()
            else: asked.append(self.path); body = (parts / self.path[1:]).read_bytes()
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", "application/vnd.apple.mpegurl" if self.path == "/live.m3u8" else "video/mp2t")
            self.end_headers(); self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Live); threading.Thread(target=server.serve_forever, daemon=True).start()
    url, folder = f"http://127.0.0.1:{server.server_port}/live.m3u8", tempfile.mkdtemp(prefix="programs-")
    python = sys.executable if starter == "launcher" else BASE
    opened = subprocess.Popen([BASE, __file__, "--app", how, program, python, url, folder], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    under, name = [], "msedge.exe" if program == "edge" else "ffmpeg.exe"
    def named(each):
        try: return each.name()
        except psutil.Error: return "gone"
    try:
        while not any(named(each) == name for each in under) or program == "ffmpeg" and len(asked) < 4:
            if time.time() - began > 90 or opened.poll() is not None:
                opened.kill(); return f"{how} {program} {starter} {ending}: NOT READY, {[named(e) for e in under]}, {opened.stdout.read()[-900:]}"
            time.sleep(0.2); under = psutil.Process(opened.pid).children(recursive=True)
        time.sleep(1.5); under = psutil.Process(opened.pid).children(recursive=True); before = len(asked)
        names, closing = sorted(map(named, under)), time.time()
        if ending == "close": opened.stdin.write("close\n"); opened.stdin.flush(); opened.wait(20)
        else: psutil.Process(opened.pid).kill(); opened.wait(20)
        took, left = time.time() - closing, []
        for wait in (1, 7):
            time.sleep(wait); left.append(sorted(named(each) for each in under if each.is_running()))
        return f"{how} {program} {starter} {ending}: app gone in {took:.2f} s; ran {names}; 1 s after {left[0]}; 8 s after {left[1]}; {len(asked) - before} parts read after"
    finally:
        for each in under:
            try: each.kill()
            except psutil.Error: pass


def measure():
    import imageio_ffmpeg, shutil
    bin = Path(tempfile.mkdtemp(prefix="programs-bin-")); shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), bin / "ffmpeg.exe")
    os.environ["PATH"] = f"{bin}{os.pathsep}{os.environ['PATH']}"
    os.environ["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).parents[2]), *(each for each in sys.path[1:] if each)])
    parts = Path(tempfile.mkdtemp(prefix="programs-parts-"))
    subprocess.run([bin / "ffmpeg.exe", "-v", "error", "-f", "lavfi", "-i", "sine=d=240", "-c:a", "aac", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0", "-hls_segment_filename", f"{parts}/%d.ts", f"{parts}/all.m3u8"], check=True)
    cases = [(how, program, starter, "close") for how in ("now", "job") for program, starter in (("ffmpeg", "exe"), ("ffmpeg", "launcher"), ("edge", "exe"))]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for said in pool.map(lambda each: case(parts, *each), [*cases, ("now", "ffmpeg", "exe", "crash"), ("job", "ffmpeg", "exe", "crash"), ("job", "edge", "exe", "crash")]):
            print("MEASURE", said, flush=True)


if pytest:
    @pytest.mark.skipif(sys.platform != "win32", reason="Windows")
    @pytest.mark.timeout(400)
    def test_programs(capfd):
        argv = ["uv", "run", "--with", "psutil==7.1.0", "--with", "imageio-ffmpeg==0.6.0", "python", "-u", __file__, "--measure"]
        with capfd.disabled():
            print("", flush=True)
            assert subprocess.run(argv, cwd=Path(__file__).parents[3]).returncode == 0

if __name__ == "__main__":
    match sys.argv[1:]:
        case ["--app", *given]: app(*given)
        case ["--child"]: sys.exit(child())
        case ["--measure"]: measure()
