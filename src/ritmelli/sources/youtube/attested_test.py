import json
import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any

import pytest

from ritmelli.sources.youtube import address, attested
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

VIDEO = "V2V9-9VhYJo"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
NOT_A_BOT = RuntimeError(
    f"ERROR: [youtube] {VIDEO}: Sign in to confirm you\u2019re not a bot. Use "
    "--cookies-from-browser or --cookies for the authentication."
)
FAST = {"url": "https://media.example/fast", "id": VIDEO}
USUAL = {"url": "https://media.example/usual", "id": VIDEO}
PROGRAM = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
PAGE = '<script>ytcfg.set({"VISITOR_DATA":"attested-1","HL":"en"})</script>'
PLAYED = b'{"url":"https://www.youtube.com/api/stats/atr?ns=yt&docid=dQw4w9WgXcQ"}'
SHOWN = "<html><body>Mozilla/5.0 (Windows) HeadlessChrome/158 Edg/158</body></html>"
PROBE = "data:text/html,<script>document.write(navigator.userAgent)</script>"
PLACE = attested.place
START = attested.start

Begun = list[Callable[[], None]]
Run = Callable[[Sequence[str], float], tuple[int, str]]


def kept() -> dict[str, Any]:
    return json.loads(attested.place.read_text(encoding="utf-8"))


def plant(visitor: str | None, at: float) -> None:
    written = json.dumps({"visitor": visitor, "at": at, "running": False})
    attested.place.write_text(written, encoding="utf-8")


def edge_run(asked: list[list[str]], page: str, log: bytes, shown: str = SHOWN) -> Run:
    def run(argv: Sequence[str], timeout: float) -> tuple[int, str]:
        assert timeout == 30
        asked.append(list(argv))
        if argv[-1] == attested.SHOW_AGENT:
            return 0, shown
        named = next(arg for arg in argv if arg.startswith("--log-net-log="))
        Path(named.partition("=")[2]).write_bytes(log)
        return 0, page

    return run


def late(argv: Sequence[str], timeout: float) -> tuple[int, str]:
    raise TimeoutError(f"{argv[0]} ran past {timeout} s")


def test_after_a_not_a_bot_on_the_music_visitor_the_fast_stream_asks_with_the_attested(
    monkeypatch: pytest.MonkeyPatch, attested_apart: Begun
) -> None:
    monkeypatch.setattr(address, "breaker", 0)
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    trusted = {"attested-1"}

    def by_visitor(options: dict[str, Any]) -> object:
        if "extractor_args" not in options:
            return USUAL
        asked = options["extractor_args"]["youtube"]["visitor_data"]
        return FAST if set(asked) & trusted else NOT_A_BOT

    made = plant_youtube_dl(monkeypatch, {WATCH: by_visitor})
    assert address.resolve(VIDEO)["stream"] == USUAL["url"]
    assert (len(attested_apart), kept()["running"]) == (1, True)
    plant("attested-1", attested.clock())
    monkeypatch.setattr(address, "breaker", 0)
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    fast = made[-1].options["extractor_args"]["youtube"]
    assert fast["visitor_data"] == ["attested-1"]
    trusted.clear()
    monkeypatch.setattr(address, "breaker", 0)
    assert address.resolve(VIDEO)["stream"] == USUAL["url"]
    assert kept() == {"visitor": None, "at": 0.0, "running": False}


def test_an_attestation_keeps_the_visitor_only_when_the_player_sent_its_attestation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, now = attested.place.parent, 2_000_000_000.0
    monkeypatch.setattr(attested, "clock", lambda: now)
    for name in ("ritmelli-edge-old", "ritmelli-edge-60", "other-old"):
        (root / name).mkdir()
        (root / name / "net.json").write_bytes(b"")
    (root / "ritmelli-edge-file").write_bytes(b"")
    for name, age in (("ritmelli-edge-60", 60), ("ritmelli-edge-old", 61)):
        os.utime(root / name, (now - age, now - age))
    for name in ("other-old", "ritmelli-edge-file"):
        os.utime(root / name, (now - 61, now - 61))
    asked: list[list[str]] = []
    qoe = b'{"url":"https://www.youtube.com/api/stats/qoe?ns=yt"}'
    cases = [
        (PAGE, PLAYED, None, "attested-1"),
        (PAGE, qoe, None, None),
        ("<html></html>", PLAYED, None, None),
        ("<html></html>", PLAYED, "attested-0", "attested-0"),
    ]
    for page, log, before, after in cases:
        at = now if before is None else now - 1
        plant(before, 0.0 if before is None else at)
        monkeypatch.setattr(attested, "run", edge_run(asked, page, log))
        attested.attest(PROGRAM)
        assert kept() == {"visitor": after, "at": at, "running": False}
    left = ["other-old", "ritmelli-edge-60", "ritmelli-edge-file", "visitor.json"]
    assert sorted(path.name for path in root.iterdir()) == left
    for failed in (late, edge_run([], PAGE, PLAYED, "<html></html>")):
        plant(None, 0.0)
        monkeypatch.setattr(attested, "run", failed)
        attested.attest(PROGRAM)
        assert kept() == {"visitor": None, "at": now, "running": False}
    folder = Path(asked[0][4].partition("=")[2])
    edge = [str(PROGRAM), "--headless=new", "--no-first-run", "--dump-dom"]
    edge.append(f"--user-data-dir={folder}")
    assert asked[:2] == [
        [*edge, PROBE],
        [
            *edge,
            "--mute-audio",
            "--autoplay-policy=no-user-gesture-required",
            "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4",
            "--user-agent=Mozilla/5.0 (Windows) Chrome/158 Edg/158",
            f"--log-net-log={folder / 'net.json'}",
            "--virtual-time-budget=20000",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ],
    ]
    assert folder.parent == attested.place.parent
    assert (folder.name.startswith("ritmelli-edge-"), folder.exists()) == (True, False)
    held: list[IO[bytes]] = []

    def holding(argv: Sequence[str], timeout: float) -> tuple[int, str]:
        held.append(Path(argv[4].partition("=")[2], "held.bin").open("wb"))
        return edge_run([], PAGE, PLAYED)(argv, timeout)

    monkeypatch.setattr(attested, "run", holding)
    attested.attest(PROGRAM)
    for each in held:
        each.close()
    assert kept()["visitor"] == "attested-1"


def test_one_attestation_at_a_time_a_dead_one_redone_and_a_new_one_past_the_trust(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    begun: Begun = []

    def thread(target: Callable[[], None]) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: begun.append(target))

    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    monkeypatch.setattr(attested, "start", START)
    monkeypatch.setattr(attested.threading, "Thread", thread)
    attested.refresh()
    for wait, page in ((60.0, "<html></html>"), (600.0, PAGE), (2400.0, PAGE)):
        now[0] += wait - 1
        attested.refresh()
        started = len(begun)
        now[0] += 1
        attested.refresh()
        assert len(begun) == started + 1
        monkeypatch.setattr(attested, "run", edge_run([], page, PLAYED))
        begun[-1]()
    assert attested.visitor() == "attested-1"
    attested.forget("attested-0")
    assert attested.visitor() == "attested-1"
    now[0] += 2400.0
    assert attested.visitor() is None
    for wrong in ({"visitor": 1}, {"at": "x"}, {"running": 1}):
        shaped = {"visitor": "v", "at": now[0], "running": False} | wrong
        attested.place.write_text(json.dumps(shaped), encoding="utf-8")
        assert attested.visitor() is None
    now[0] = 599.0
    attested.refresh()
    assert len(begun) == 4
    now[0] = 600.0
    attested.refresh()
    assert len(begun) == 5


def test_edge_in_either_folder_and_nothing_starts_without_it_or_with_a_held_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, attested_apart: Begun
) -> None:
    plain, x86 = tmp_path / "plain", tmp_path / "x86"
    monkeypatch.setenv("ProgramFiles", str(plain))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    attested.refresh()
    assert (attested.edge(), attested_apart) == (None, [])
    assert not attested.place.exists()
    fast = address.stream_options(True)["extractor_args"]["youtube"]
    assert fast["visitor_data"] == ["visitor-1"]
    for name, root in (("ProgramFiles", plain), ("ProgramFiles(x86)", x86)):
        monkeypatch.setenv(name, str(root))
        program = root / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        program.parent.mkdir(parents=True)
        program.write_bytes(b"")
        assert attested.edge() == program
    assert PLACE.parent == Path(tempfile.gettempdir())
    swap = os.replace

    def held(_: object, __: object) -> None:
        raise PermissionError(13, "the file is open in another process")

    plant("attested-1", attested.clock())
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", held)
    attested.forget("attested-1")
    plant(None, 0.0)
    attested.refresh()
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["plain", "visitor.json", "x86"]
    monkeypatch.setattr(attested.os, "replace", swap)
    attested.place.write_text("{", encoding="utf-8")
    attested.forget("attested-1")
    attested.refresh()
    assert (attested_apart, attested.visitor()) == ([], None)
    assert attested.place.read_text(encoding="utf-8") == "{"
