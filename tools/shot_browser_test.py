import asyncio
import json
import queue
import runpy
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
import shot
import shot_test
from shot_test import READY, TOOL, evaluated, options, shoot, started

CONTEXT = {"browserContextId": "c"}
LISTENS = """import sys, time
sys.stderr.write("DevTools listening on ws://127.0.0.1:9/x\\n")
sys.stderr.flush()
time.sleep(30)"""
SILENT = "import time; time.sleep(30)"
ECHO = "import sys; print(open(sys.argv[1]).read(), flush=True); sys.stdin.read()"
STORED = ["--expect", "body=empty then written"]
STORE = b"""<body><script>
const before = localStorage.getItem("shot") ?? "empty";
localStorage.setItem("shot", "written");
document.body.textContent = `${before} then ${localStorage.getItem("shot")}`;
document.body.dataset.ready = "1";
</script>"""


class Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(STORE)


@pytest.mark.timeout(10)
def test_a_shot_in_an_open_browser_starts_only_its_mock_and_closes_its_own_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shot, "READY", 0.2)
    monkeypatch.setitem(shot_test.RESULTS, "Target.createBrowserContext", CONTEXT)
    argv = options(tmp_path, "1x1")
    code, made, asked = shoot(monkeypatch, {READY: ...}, argv, None, shared=True)
    assert (code, capsys.readouterr().out) == (1, "PASS browser\nFAIL ready\n")
    assert [command for command, _ in made] == [[*shot.MOCK, argv[1]]]
    assert [*asked[:2], *asked[-2:]] == [
        ("Target.createBrowserContext", {"disposeOnDetach": True}, None),
        ("Target.createTarget", {"url": "about:blank"} | CONTEXT, None),
        evaluated(READY),
        ("Target.disposeBrowserContext", CONTEXT, None),
    ]


@pytest.mark.timeout(10)
def test_a_shot_in_a_browser_that_is_gone_fails_its_browser_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started(monkeypatch, "pass", None)
    with socket.socket() as refusing:
        refusing.bind(("127.0.0.1", 0))
        port = refusing.getsockname()[1]
        argv = [*options(tmp_path, "1x1"), "--browser", f"ws://127.0.0.1:{port}/x"]
        code = asyncio.run(shot.shoot(argv))
    assert (code, capsys.readouterr().out) == (1, "FAIL browser\n")


@pytest.mark.timeout(10)
def test_a_browser_and_a_mock_that_print_nothing_are_ended_after_the_wait_for_a_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float | None] = []

    class Shortened(queue.Queue[bytes]):
        def get(self, block: bool = True, timeout: float | None = None) -> bytes:
            waited.append(timeout)
            return super().get(block, 0.5)

    shortened = SimpleNamespace(Queue=Shortened, Empty=queue.Empty)
    monkeypatch.setattr(shot, "queue", shortened)
    monkeypatch.setattr(shot_test, "MOCK", SILENT)
    started(monkeypatch, SILENT, None)
    with pytest.raises(TimeoutError, match=r"^the mock printed no ports in 60\.0 s$"):
        asyncio.run(shot.shoot(options(tmp_path, "1x1")))
    assert waited == [60.0, 60.0]


@pytest.mark.timeout(10)
def test_open_prints_the_address_of_its_browser_and_ends_it_when_its_input_ends(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made = started(monkeypatch, LISTENS, None)
    read: list[tuple[str, bool]] = []

    def ended() -> str:
        read.append((capsys.readouterr().out, made[0][1].poll() is None))
        return ""

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=ended))
    monkeypatch.setattr(sys, "argv", [str(TOOL), "--open"])
    runpy.run_path(str(TOOL), run_name="__main__")
    killed = made[0][1].returncode != 0
    assert (read, killed) == ([("ws://127.0.0.1:9/x\n", True)], True)


@pytest.mark.skipif(sys.platform != "win32", reason="Edge")
@pytest.mark.timeout(30)
def test_what_a_shot_stores_in_its_page_the_next_shot_in_the_same_browser_does_not_see(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shot, "MOCK", (sys.executable, "-c", ECHO))
    monkeypatch.setattr(shot, "EXPECT", 0.5)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Page) as server,
        shot.opened() as address,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        ports = {"pc": f"http://127.0.0.1:{server.server_port}"}
        (tmp_path / "seed.json").write_text(json.dumps(ports), "utf-8")
        argv = [*options(tmp_path, "800x600"), "--browser", address]
        failing = [*argv, "--expect", "body=never"]
        codes = [asyncio.run(shot.shoot(each)) for each in (failing, [*argv, *STORED])]
        server.shutdown()
    assert codes == [1, 0]
