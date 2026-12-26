"""Times how long the app takes to end, on Linux, with stand-ins for YouTube and for what only Windows has: the sound
card, the microphone filter, the window and the voice changer. The rest is the real run mode. It needs ffmpeg.
From the root of the clone: uv run python closing.py <runs> <case> <case> ...
It ends the app and removes its data folder also when a case fails. The audio stays in AUDIO, for the next run."""
import json, os, shutil, signal, statistics, subprocess, sys, tempfile, threading, time, types, urllib.error, urllib.request
from pathlib import Path

try: import pytest
except ImportError: pytest = None

AUDIO = Path(tempfile.gettempdir()) / "closing-audio"
WHICH = "head"
BASE = "afeef60c047b3d102b4aeead8d6eff3eb0c1ddc0"
PY = sys._base_executable  # the interpreter itself: the python.exe of a venv is a launcher with a second process
SECONDS = {"mix_of_hour": 3600, "song_of_90s": 90, "next_of_90s": 90}


def child():
    """The process of the source. The file SLOW says how many seconds each request takes."""
    from ritmelli.sources import child as real

    def slow(op): return json.loads(Path(os.environ["SLOW"]).read_text()).get(op, 0)
    def after(op, answer): return lambda request, _: (time.sleep(slow(op)), answer(request))[1]
    def hit(video): return dict(ref=f"youtube:{video}", title=video, duration=float(SECONDS[video]), channel="x", thumb=None)

    def download(request, progress):
        video, data = request["target"], (AUDIO / f"{request['target']}.webm").read_bytes()
        whole = Path(request["folder"]) / f"{video}.webm"
        whole.parent.mkdir(parents=True, exist_ok=True)
        part = whole if request.get("temporary") else whole.with_name(whole.name + ".part")
        with part.open("wb") as file:
            for n in range(20):
                file.write(data[n * len(data) // 20 : (n + 1) * len(data) // 20]); file.flush()
                progress((n + 1) / 20); time.sleep(slow("download") / 20)
        part.rename(whole)
        return dict(file=whole.name, hit=hit(video))

    source = types.ModuleType("ritmelli.sources.youtube.source")
    source.said = lambda error: (str(error), True)
    source.ANSWERS = dict(
        download=download, warm=lambda *_: None, songs=lambda *_: [], channel=lambda *_: "x", album_track=lambda *_: None,
        edge=lambda *_: subprocess.run(["/usr/bin/sleep", "60"], timeout=3),
        search=after("search", lambda _: []), similar=lambda *_: [dict(hit=hit("next_of_90s"), kind="song")],
        resolve=after("resolve", lambda r: dict(stream=str(AUDIO / f"{r['target']}.webm"), id=r["target"], title="x",
                                                duration=90.0, channel="x", thumb=None)))
    sys.modules[source.__name__] = source
    return real.main(["youtube"])


def voice():
    """The voice changer: it does not read the stop while it listens, for 3 s."""
    print("ready", flush=True)
    for n in range(12): print(f"listening {n / 12}", flush=True); time.sleep(0.25)
    print("measured 112.0 1.0", flush=True)
    for line in sys.stdin:
        if line.strip() == "stop": return 0


def app(data):
    sys.modules["sounddevice"] = types.ModuleType("sounddevice")
    from ritmelli.audio.effects import SendVoicePreset
    from ritmelli.features.voice.state import Pedal
    from ritmelli.kernel.effect import executors
    from ritmelli.machine import single_instance
    from ritmelli.ports.sound_device import start
    from ritmelli.ports.voice_changer import run as voice_changer
    from ritmelli.ports.win_volume.run import Devices
    from ritmelli.ports.window import run as window
    from ritmelli.sources import children
    from ritmelli.storage.legacy import folder
    from ritmelli.transports import run

    def show(url, *_): print("URL", url, flush=True); window.close_asked.wait()

    real, taken = run.mixed_executors, executors("mock", ("ritmelli.audio",))[SendVoicePreset]
    run.mixed_executors = lambda: {**real(), SendVoicePreset: taken}
    start.above_normal, start.sound_thread, start.voice_dll = lambda: None, lambda: lambda: None, lambda: None
    start.open_existing = voice_changer.open_existing = lambda *_: None
    start.start_volume, start.devices = lambda *_: lambda: None, lambda: Devices((), (), None, None)
    start.tick_ms = lambda: int(time.monotonic() * 1000)
    children.argv = lambda _: [sys.executable, __file__, "--child"]
    voice_changer.argv = lambda _: [sys.executable, __file__, "--voice"]
    run.pedal_of = lambda manifest, _: Pedal(tuple(each.id for each in manifest.voices))
    single_instance.claim, folder.base, window.show, run.PORT = lambda name: name, lambda: Path(data), show, 0
    return run.main([])


def left():
    import psutil
    found = 0
    for each in psutil.process_iter():
        try: line = each.cmdline()
        except psutil.Error: continue
        found += line[-1:] == ["--child"] and Path(__file__).name in line[-2]
    return found


def opened(pid):
    import psutil
    return psutil.Process(pid).children(recursive=True)


def names(processes):
    import psutil
    said = []
    for each in processes:
        try: said.append(f"{each.name()} {each.cmdline()[-1:]}")
        except psutil.Error: pass
    return said


class App:
    def __init__(self):
        self.data = Path(tempfile.mkdtemp(prefix="closing-"))
        (self.data / "Ritmelli" / "logs").mkdir(parents=True)
        self.library, self.lines, self.others, self.process = self.data / "Ritmelli" / "library", [], [], None

    def open(self):
        self.slow(); self.start()
        for name, args in (("dismiss_welcome", {}), ("telemetry", {"on": False}), ("autoplay", {"on": False})): self.send(name, **args)
        time.sleep(1.5)

    def slow(self, **ops): (self.data / "slow.json").write_text(json.dumps(ops))

    def start(self):
        env, self.url = os.environ | {"SLOW": str(self.data / "slow.json")}, None
        self.process = subprocess.Popen([PY, __file__, "--app", str(self.data)], env=env, text=True,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.reader = threading.Thread(target=self.read, daemon=True); self.reader.start()
        self.wait(lambda: self.url, "the app did not start")

    def read(self):
        for line in self.process.stdout:
            self.lines.append((time.time(), line.strip()))
            if line.startswith("URL "): self.url = line.split()[1].partition("/t/")[0]

    def wait(self, true, what):
        end = time.time() + 60
        while not true():
            if time.time() > end: raise SystemExit("\n".join([what, *(line for _, line in self.lines[-20:])]))
            time.sleep(0.05)

    def send(self, name, to=None, cookie="", **args):
        asked = urllib.request.Request(f"{to or self.url}/api/command/{name}", json.dumps(args).encode(), {"Cookie": cookie})
        try:
            with urllib.request.urlopen(asked, timeout=60) as reply: self.headers = reply.headers; return reply.status
        except urllib.error.HTTPError as error: return error.code
        except OSError as error: return type(error).__name__

    def end(self):
        """The children end by themselves once the app is gone and their request, of up to 20 s, is over."""
        if self.process: self.process.kill(); self.process.wait()
        while left(): time.sleep(0.2)
        shutil.rmtree(self.data, ignore_errors=True)

    def later(self, name, **args):
        threading.Thread(target=lambda: self.others.append((name, self.send(name, **args))), daemon=True).start()

    def events(self, to=None, cookie=""):
        return urllib.request.urlopen(urllib.request.Request(f"{to or self.url}/api/events", headers={"Cookie": cookie}))

    def state(self):
        with self.events() as lines:
            while next(lines) != b"event: state\n": pass
            return json.loads(next(lines).removeprefix(b"data: "))["state"]

    def saved(self, video):
        self.send("save", youtube_id=video)
        self.wait(lambda: self.state()["library"]["shelf"], "the song did not reach the shelf")
        return self.state()["library"]["shelf"][0]["id"]

    def close(self):
        family = opened(self.process.pid); had = names(family)
        began, before = time.time(), self.lines[:]
        reply, code = self.send("shutdown"), self.process.wait(90)
        took = time.time() - began
        alive, still = names(each for each in family if each.is_running()), left()
        self.reader.join(2)
        said = [line for at, line in self.lines[len(before):] if at >= began]
        print(f"  {took:.2f} s, shutdown {reply}, exit code {code}, source processes left {still}, "
              f"others {self.others}, printed {said or 'nothing'}; processes of the app before {had}, left {alive}", flush=True)
        while left(): time.sleep(0.2)
        return took


def nothing(app): pass
def waveform(app, clients=1, mix="mix_of_hour", wait=3):
    ref = f"shelf:{app.saved(mix)}"; time.sleep(3)
    for _ in range(clients): app.later("waveform", ref=ref)
    time.sleep(wait)
def waveform_two(app): waveform(app, 2)
def waveform_12s(app): waveform(app, 1, "mix_of_4hrs", 12)
def waveform_two_12s(app): waveform(app, 2, "mix_of_4hrs", 12)
def phones(app):
    app.wait(lambda: app.state()["pairing"]["home_url"], "this machine has no network address")
    for n in range(3):
        app.send("show_pairing", path="/"); pairing = app.state()["pairing"]
        home = pairing["home_url"].partition("/t/")[0]
        if app.send("pair", to=home, code=pairing["code"], device=f"phone {n}") != 200: raise SystemExit("not paired")
        page = app.events(home, app.headers["Set-Cookie"].split(";")[0])
        threading.Thread(target=page.read, daemon=True).start()
def search(app, seconds=8): app.slow(search=seconds); app.later("search", text="vela"); time.sleep(1.5)
def search_phones(app): phones(app); search(app)
def load(app): app.slow(resolve=8); app.later("play_now", youtube_id="song_of_90s"); time.sleep(1.5)
def next_song(app):
    started = lambda: set(Path(tempfile.gettempdir()).glob("ritmelli-next-*/*"))
    record, before = app.saved("song_of_90s"), started(); app.slow(download=15)
    app.send("play", id=record); app.send("autoplay", on=True)
    app.wait(lambda: started() - before, "the next song did not start to download")
    time.sleep(1)
def download(app): app.slow(download=12); app.send("save", youtube_id="song_of_90s"); time.sleep(6)
def voice_listens(app): app.send("voice_effect", id="voice-changer"); time.sleep(2)
def voice_stops(app): app.send("voice_effect", id="voice-changer"); time.sleep(1.2); app.later("voice_effect", id="none"); time.sleep(0.1)


def after_download(app):
    download(app); app.close(); files = sorted(each.name for each in app.library.iterdir())
    app.slow(); app.start(); library = app.state()["library"]
    print(f"  files {files}, next start: shelf {library['shelf']}, unread {library['unread']}; saved again: {app.saved('song_of_90s')}")
def setting(app, level=0.31, wait=0.1):
    app.send("volume", level=level); time.sleep(wait); app.close()
    disk = json.loads((app.library / "settings.json").read_text())["values"]["mix.volume"]
    app.start(); state = app.state()["mix"]["volume"]
    print(f"  sent {level}, in settings.json {disk}, at the next start {state}: {'kept' if disk == state == level else 'LOST'}", flush=True)
def write(app): search(app, 20); setting(app, 0.32, 0)
def busy(app):
    loops = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(8)]
    try: search(app, 20); app.close()
    finally: [each.kill() for each in loops]
def page(app):
    """uv run --with playwright==1.56.0 python closing.py 5 page"""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as made, made.chromium.launch(channel="chrome") as browser:
        view = browser.new_page(); view.goto(f"{app.url}/t/ritmelli/"); search(app, 20)
        view.get_by_role("button", name="Shut down").first.click()
        with view.expect_response("**/api/command/shutdown") as reply: view.locator("dialog[open] button.yes").click()
        app.process.wait(90); time.sleep(2)
        print(f"  shutdown {reply.value.status}, the page shows {view.locator('body').inner_text().count('Ritmelli is off')} x 'Ritmelli is off'")


def lost():
    """The keeper alone: a command that writes, sent right before the stop."""
    from ritmelli.kernel import Role
    from ritmelli.kernel.command import Registry
    from ritmelli.kernel.keeper_test import Set, kept
    count = 0
    for _ in range(20):
        saved = []
        keeper = kept(Registry({"set": Set}, (), {}), "storage", lambda effect, _: saved.append(effect.ref))
        keeper.start(); keeper.subscribe(lambda _: time.sleep(0.02))
        keeper.submit("set", {"n": 1}, Role.PC, ""); keeper.stop(); time.sleep(0.1)
        count += saved != ["first", "second"]
    print(f"lost: the write was lost in {count} of 20")


def outlives(argv, request, program, most):
    """Closes the children while one of them runs a program, and says for how long the program goes on."""
    from ritmelli.sources import children

    def under(pid, *named):
        return set(subprocess.run(["pgrep", "-P", str(pid), *named], capture_output=True, text=True).stdout.split())

    if hasattr(children, "stopped"): children.stopped.clear()
    folder, told, found, end, before = tempfile.mkdtemp(prefix="closing-"), [], set(), time.time() + 45, under(os.getpid())
    children.argv = argv
    children.once("youtube", {**request, "folder": folder}, None, lambda _: None, told.append)
    source = under(os.getpid()) - before
    try:
        while not found:
            if told or time.time() > end: raise SystemExit(f"the child did not run {program}: {told}")
            time.sleep(0.02); found = under(*source, "-f", program)
        time.sleep(0.3); children.close(); closed = time.time()
        while (runs := any(Path("/proc", pid).exists() for pid in found)) and time.time() - closed < most: time.sleep(0.02)
        print(f"  {program} {'still runs' if runs else 'ended'} {time.time() - closed:.2f} s after children.close", flush=True)
    finally:
        for pid in source | found: subprocess.run(["kill", "-9", pid], capture_output=True)
        shutil.rmtree(folder, ignore_errors=True)


def edge_stand_in():
    """The child runs a program and ends it after 3 s, as it ends Edge after 30 s."""
    outlives(lambda _: [sys.executable, __file__, "--child"], {"op": "edge"}, "/usr/bin/sleep 60", 6)


def deno():
    """The real child and yt-dlp. It needs YouTube: uv run --with deno==2.9.8 python closing.py 5 deno"""
    from ritmelli.sources import child
    outlives(child.argv, {"op": "download", "target": "dQw4w9WgXcQ"}, "deno run", 20)


ALONE = {"lost": lost, "edge_stand_in": edge_stand_in, "deno": deno}


def stop(*_):
    """The first signal cleans up, and one more does not cut that."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    sys.exit(1)


def audio():
    AUDIO.mkdir(exist_ok=True)
    for video, seconds in SECONDS.items():
        if not (whole := AUDIO / f"{video}.webm").exists():
            sound = ["-f", "lavfi", "-i", f"anoisesrc=d={seconds}:a=0.1:r=48000", "-ac", "2", "-c:a", "libopus", "-b:a", "32k"]
            subprocess.run(["ffmpeg", "-v", "error", "-y", *sound, AUDIO / "part.webm"], check=True); (AUDIO / "part.webm").rename(whole)


def main(runs, *cases):
    signal.signal(signal.SIGTERM, stop)
    if set(cases) - set(ALONE): audio()
    for case in cases:
        print(case, flush=True); took = []
        if case in ALONE:
            for _ in range(int(runs)): ALONE[case]()
            continue
        for _ in range(int(runs)):
            app = App()
            try:
                app.open(); globals()[case](app)
                if app.process.poll() is None and case not in ("after_download", "setting", "write"): took.append(app.close())
            finally: app.end()
        if took: print(f"{case}: median {statistics.median(took):.2f} s, from {min(took):.2f} to {max(took):.2f}", flush=True)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.timeout(560)
def test_closing_on_windows(capfd):
    import re
    root = Path(__file__).parents[3]
    if WHICH == "base":
        tree = Path(tempfile.gettempdir()) / "base-tree"
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", BASE], cwd=root, check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", tree, BASE], cwd=root, check=True)
    else:
        tree = root
    argv = ["uv", "run", "--with", "psutil==7.1.0", "--with", "imageio-ffmpeg==0.6.0", "python", "-u", __file__, "--measure", str(tree)]
    with capfd.disabled():
        print(f"\nPROOF {WHICH}", flush=True)
        code = subprocess.run([*argv, "5", "nothing", "waveform", "waveform_two", "search"], cwd=root).returncode
    assert code == 0


def measure(tree, runs, *cases):
    import imageio_ffmpeg
    bin = Path(tempfile.gettempdir()) / "closing-bin"; bin.mkdir(exist_ok=True)
    shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), bin / "ffmpeg.exe")
    os.environ["PATH"] = f"{bin}{os.pathsep}{os.environ['PATH']}"
    os.environ["PYTHONPATH"] = os.pathsep.join([str(Path(tree) / "src"), *(each for each in sys.path[1:] if each)])
    said = "import ritmelli.transports.run as r, sys, platform; print(platform.platform(), r.__file__, getattr(r, 'REPLY_WAIT', 'no REPLY_WAIT'))"
    subprocess.run([PY, "-c", said], check=True)
    main(runs, *cases)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["--app", data]: sys.exit(app(data))
        case ["--child"]: sys.exit(child())
        case ["--voice"]: sys.exit(voice())
        case ["--measure", tree, runs, *cases]: measure(tree, runs, *cases)
