import json
import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any, NoReturn

import pytest

from ritmelli import diagnostics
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
PLAYED = b'{"url":"https://www.youtube.com/api/stats/atr?ns=yt"}'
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


def refused(*_: object) -> NoReturn:
    raise PermissionError(13, "tok_segredo", r"C:\Users\fulano\Music\Nome Secreto.m4a")


def disk_failed(*_: object, **__: object) -> NoReturn:
    raise OSError(28, "tok_segredo", r"C:\Users\fulano\Music\Nome Secreto.m4a")


def watched(step: Callable[..., None], folder_there: list[bool]) -> Callable[..., None]:
    def watching(*args: object, **numbers: object) -> None:
        folder_there.append(any(attested.place.parent.glob("ritmelli-edge-*")))
        step(*args, **numbers)

    return watching


def new_child(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[str], object], *visitors: str
) -> list[str]:
    """What the child asks YouTube with: a visitor, or `usual` for the usual stream."""
    asked: list[str] = []

    def by_stream(options: dict[str, Any]) -> object:
        fast = options.get("extractor_args")
        asked.extend(fast["youtube"]["visitor_data"] if fast else ["usual"])
        return answer(asked[-1])

    monkeypatch.setattr(address, "breaker", 0)
    plant_music(monkeypatch, *(FakeMusic(visitor, {}) for visitor in visitors))
    plant_youtube_dl(monkeypatch, {WATCH: by_stream})
    return asked


def test_a_refusal_holds_in_every_child_until_edge_attests_a_new_visitor(
    monkeypatch: pytest.MonkeyPatch, attested_apart: Begun
) -> None:
    def refused_meanwhile(*how: Any) -> tuple[int, str]:
        attested.refuse("attested-0", True)
        return edge_run([], PAGE, PLAYED)(*how)

    now = [2_000_000_000.0]
    monkeypatch.setattr(attested, "clock", lambda: now[0])
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    monkeypatch.setattr(attested, "run", refused_meanwhile)
    answers = {"usual": USUAL, "visitor-1": NOT_A_BOT}

    def answer(asked: str) -> object:
        return answers.get(asked, FAST)

    first = new_child(monkeypatch, answer, "visitor-1")
    assert address.resolve(VIDEO)["stream"] == USUAL["url"]
    second = new_child(monkeypatch, answer, "visitor-2")
    assert address.resolve(VIDEO)["stream"] == USUAL["url"]
    assert (len(attested_apart), kept()["running"]) == (1, True)
    attested_apart.pop()()
    assert address.resolve(VIDEO)["stream"] == FAST["url"]
    third = new_child(monkeypatch, answer, "visitor-3")
    address.resolve(VIDEO)
    now[0] += attested.TRUST
    address.resolve(VIDEO)
    assert (first, second) == (["visitor-1", "usual"], ["usual", "attested-1"])
    assert third == ["attested-1", "visitor-3"]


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
    plant("attested-0", now[0])
    news = (look and plant(f"attested-{look}", now[0]) for look in (0, 2, 0, 1))
    monkeypatch.setattr(attested, "clock", lambda: next(news, None) or now[0])
    assert attested.visitor() == "attested-1"
    now[0] += 2400.0
    assert attested.visitor() is None
    for wrong in ({"at": float("nan")}, {"visitor": 1}, {"at": "x"}, {"running": 1}):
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

    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", held)
    plant(None, 0.0)
    attested.refresh()
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["plain", "visitor.json", "x86"]
    monkeypatch.setattr(attested.os, "replace", swap)
    attested.place.write_text("{", encoding="utf-8")
    attested.refresh()
    assert (attested_apart, attested.visitor()) == ([], None)
    assert attested.place.read_text(encoding="utf-8") == "{"


def test_each_attestation_tells_how_it_ended_and_how_long_it_took_and_no_text(
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[dict[str, Any]],
    attested_apart: Begun,
) -> None:
    now = [50.0]
    page = PAGE.replace("attested-1", "tok_segredo")

    def attest(run: Run) -> None:
        def slow(argv: Sequence[str], timeout: float) -> tuple[int, str]:
            now[0] += 3.0
            return run(argv, timeout)

        monkeypatch.setattr(attested, "run", slow)
        attested.attest(PROGRAM)

    monkeypatch.setattr(attested.time, "monotonic", lambda: now[0])
    there: list[bool] = []
    with monkeypatch.context() as watch:
        watch.setattr(attested.disk, "write", watched(attested.disk.write, there))
        watch.setattr(diagnostics, "reason", watched(diagnostics.reason, there))
        attest(edge_run([], page, PLAYED))
    assert there == [True, True]
    attest(edge_run([], page, PLAYED, "<html></html>"))
    attest(edge_run([], "<html></html>", PLAYED))
    attest(edge_run([], page, b""))
    attest(late)
    attest(refused)
    attest(lambda argv, _: (0, SHOWN if argv[-1] == PROBE else page))
    plant(None, 0.0)
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    attested.refresh()
    assert kept()["running"]
    with monkeypatch.context() as disk:
        disk.setattr(attested.os, "mkdir", disk_failed)
        attested_apart.pop()()
    assert not kept()["running"]
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", refused)
    attest(edge_run([], page, PLAYED))
    with monkeypatch.context() as disk:
        disk.setattr(attested.os, "stat", disk_failed)
        attest(edge_run([], page, PLAYED))
        disk.setattr(attested.os, "mkdir", disk_failed)
        attest(edge_run([], page, PLAYED))
    for each in recorded:
        del each["at"], each["up"]
    ended = [
        ("youtube.attested", 6.0),
        ("youtube.attest_no_agent", 3.0),
        ("youtube.attest_no_visitor", 6.0),
        ("youtube.attest_not_played", 6.0),
        ("youtube.attest_late", 3.0),
        ("youtube.attest_not_run", 3.0),
        ("youtube.attest_not_run", 6.0),
        ("youtube.attest_not_run", 0.0),
        ("youtube.attest_file_held", 6.0),
        ("youtube.attest_file_held", 6.0),
        ("youtube.attest_not_run", 0.0),
    ]
    shared = {"process": "app", "kind": "reason", "opens": False}
    assert recorded == [
        {**shared, "code": code, "numbers": {"took_seconds": took}}
        for code, took in ended
    ]


def test_a_child_that_can_start_none_with_no_edge_or_no_use_of_the_file_tells_it_once(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    def told_by_two() -> list[tuple[str, dict[str, float]]]:
        recorded.clear()
        attested.refresh()
        attested.refresh()
        return [(each["code"], each["numbers"]) for each in recorded]

    monkeypatch.setattr(attested, "edge", lambda: None)
    assert told_by_two() == [("youtube.attest_no_edge", {})]
    monkeypatch.setattr(attested, "edge", lambda: PROGRAM)
    assert told_by_two() == []
    attested.place.write_text("{", encoding="utf-8")
    assert told_by_two() == [("youtube.attest_file_held", {})]
    attested.told.clear()
    plant(None, 0.0)
    monkeypatch.setattr(attested.disk, "TRIES", 1)
    monkeypatch.setattr(attested.os, "replace", refused)
    assert told_by_two() == [("youtube.attest_file_held", {})]
