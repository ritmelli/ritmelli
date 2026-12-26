import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from itertools import takewhile
from pathlib import Path

import pytest

PROVED = "d0ab125efb4d1cc2d2bfcc97bd94cb73a22fdb4c"
BEFORE = "ff9e921a209e3fe7cc54972ec696eb83c941a917"
V070 = "8cacd23cfb395817b8eb3d4b39fd65300fa876a2"
ORIGIN = "https://github.com/ritmelli/ritmelli"
ROOT = Path(__file__).resolve().parents[2]
MUTED = "test_a_muted_voice_reaches_the_app_and_not_the_game_until_the_app_stops"
UNAWARE = "test_a_filter_that_does_not_know_its_microphone_writes_for_any_target"
CLOSED = "test_a_closed_filter_is_freed_once_and_refuses_each_call"
MICFX = "filter/apo/micfx.cpp"
BENCH = "filter/bench/bench.cpp"
SCENARIOS = "filter/bench/filter_test.py"
FRAMES = (
    b"    *frames = to.u32BufferFlags == BUFFER_INVALID ? 0 : to.u32ValidFrameCount;"
)
MARK = b"    return to.u32BufferFlags == BUFFER_SILENT;"
IMPORT = b"from ritmelli.ports.shared_memory.run import open_existing, tick_ms"
NO_MAP = b"""from ritmelli.ports.shared_memory.run import tick_ms


def open_existing(*_):
    return None
"""
STEP = "      - name: The filter in the filter bench, with no audio service"
ALIVE = """\
import pytest
from bench import dll


@pytest.fixture(autouse=True)
def alive(request):
    yield
    print("\\nalive after the cleanup:", dll().bench_alive(), request.node.name)
    dll().bench_clock(-1)
"""
FREED = """\
import pytest
from bench import Bench, dll
from filter_test import ONE
from filter_test import layout as layout
from filter_test import now as now
from filter_test import opened as opened
from filter_test import text as text


@pytest.fixture
def calls(monkeypatch):
    real, made = dll(), []

    class Recording:
        def __getattr__(self, name):
            def call(*args):
                made.append(name)
                return getattr(real, name)(*args)

            return call

    monkeypatch.setattr("bench.dll", Recording)
    yield made
    print("\\ncalls that reached the DLL:", made, "alive:", real.bench_alive())
    assert made.count("bench_make") == made.count("bench_free") == 1
    assert real.bench_alive() == 0


def test_closed_before_the_cleanup(calls, opened):
    _, bench = opened(None)
    assert dll().bench_alive() == 1
    bench.close()
    assert dll().bench_alive() == 0
    bench.close()
    reached = list(calls)
    refused = {
        "block": lambda: bench.block(ONE),
        "lock": bench.lock,
        "unlock": bench.unlock,
    }
    for name, call in refused.items():
        with pytest.raises(ValueError) as error:
            call()
        print("\\n", name, "after close:", repr(error.value))
    assert calls == reached


def test_the_second_filter_refused(opened, monkeypatch):
    made = []

    def second_refused(*args, **sound):
        if made:
            raise OSError("refused")
        made.append(Bench(*args, **sound))
        return made[0]

    monkeypatch.setattr("filter_test.Bench", second_refused)
    with pytest.raises(OSError, match="refused"):
        opened(None, None)
    assert dll().bench_alive() == 1
"""

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL"),
    pytest.mark.timeout(270),
]


def run(where: Path, *command: str, **more: str | None) -> tuple[int, str]:
    asked = {**os.environ, "VIRTUAL_ENV": None, "PYTHONIOENCODING": "utf-8", **more}
    env = {name: value for name, value in asked.items() if value is not None}
    done = subprocess.run(
        command,
        cwd=where,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    said = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout)
    said = said.encode("ascii", "backslashreplace").decode()
    print(f"$ {' '.join(command)}\n{said}exit {done.returncode}", flush=True)
    return done.returncode, said


def folder() -> Path:
    return Path(tempfile.mkdtemp(prefix="proof-", dir=os.environ["RUNNER_TEMP"]))


def copy_of(commit: str) -> Path:
    into = folder() / "copy"
    assert run(ROOT, "git", "worktree", "add", "--detach", str(into), commit)[0] == 0
    assert run(into, "git", "rev-parse", "HEAD")[1].strip() == commit
    return into


def built(copy: Path) -> Path:
    assert run(copy, "pwsh", "-NoProfile", "-File", r"filter\bench\build.ps1")[0] == 0
    return copy


def swap(copy: Path, file: str, old: bytes, new: bytes) -> None:
    source = (copy / file).read_bytes().replace(b"\r\n", b"\n")
    assert source.count(old) == 1, (file, old)
    (copy / file).write_bytes(source.replace(old, new))


def swap_line(copy: Path, number: int, old: bytes, new: bytes) -> None:
    lines = (copy / MICFX).read_bytes().split(b"\n")
    assert lines[number - 1].count(old) == 1, lines[number - 1]
    lines[number - 1] = lines[number - 1].replace(old, new)
    (copy / MICFX).write_bytes(b"\n".join(lines))


def shown(copy: Path) -> None:
    run(copy, "git", "--no-pager", "diff", "-U0")


def scenarios(
    copy: Path, *asked: str, **more: str | None
) -> dict[str, list[str]]:
    report = folder() / "report.xml"
    options = ["-s", "--tb=short", f"--junitxml={report}", *(asked or ["filter/bench"])]
    source = str(copy / "src")
    pytest_of = (sys.executable, "-m", "pytest")
    run(copy, *pytest_of, *options, PYTHONPATH=source, **more)
    ended: dict[str, list[str]] = {}
    if not report.exists():
        print("ended: the process died before the report", flush=True)
        return ended
    for case in ET.parse(report).getroot().iter("testcase"):
        bad = [each.tag for each in case if each.tag in ("failure", "error", "skipped")]
        ended.setdefault(case.attrib["name"], []).extend(bad)
    print("ended:", ended, flush=True)
    return ended


@pytest.fixture(scope="module")
def control() -> Path:
    return built(copy_of(PROVED))


def test_item_3(capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== ITEM 3")
        head = copy_of(PROVED)
        assert run(ROOT, "git", "fetch", "-q", "--depth=1", ORIGIN, V070)[0] == 0
        old = copy_of(V070)
        apo = old / "microfone" / "apo"
        for file in [each for each in apo.iterdir() if each.is_file()]:
            file.unlink()
        for file in sorted((head / "filter" / "apo").iterdir()):
            (apo / file.name).write_bytes(file.read_bytes())
            print(file.name, hashlib.sha256(file.read_bytes()).hexdigest())
        run(old, "git", "status", "--short")
        build = r"microfone\apo\compila.bat"
        assert run(old, "cmd", "/d", "/c", build, "0.900.0", "teste")[0] == 0
        code, said = run(old, sys.executable, r"dev\testa_filtro.py")
        assert code == 0
        assert "Ran 40 tests" in said


def test_item_5(control: Path, capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== ITEM 5, the control: a copy of the head as it is")
        ended = scenarios(control)
        assert (len(ended), any(ended.values())) == (5, False)
        print("\n== ITEM 5, the plant: line 841 asks for the hash")
        plant = copy_of(PROVED)
        whole = b"if (alvo == 0 || (m_ep != 0 && alvo != m_ep))"
        swap_line(plant, 841, whole, b"if (alvo == 0 || alvo != m_ep)")
        shown(plant)
        built(plant)
        print("\n== ITEM 5, the plant, the scenario alone, with the limit of pytest.ini")
        assert scenarios(plant, f"{SCENARIOS}::{UNAWARE}") == {UNAWARE: ["failure"]}
        print("\n== ITEM 5, the plant, each scenario but the second")
        ended = scenarios(plant, "filter/bench", f"--deselect={SCENARIOS}::{MUTED}")
        assert (len(ended), ended[UNAWARE]) == (4, ["failure"])
        print("\n== ITEM 5, the plant, the second scenario alone, outside of the CI")
        outside = {"CI": None, "BUILD_NUMBER": None}
        assert scenarios(plant, f"{SCENARIOS}::{MUTED}", **outside) == {MUTED: ["failure"]}
        print("\n== ITEM 5, the plant, each scenario, as the CI runs them")
        scenarios(plant)
        print("\n== ITEM 5, the plant, each scenario, as outside of the CI")
        scenarios(plant, CI=None, BUILD_NUMBER=None)


def with_the_dll_of(control: Path) -> Path:
    copy = copy_of(PROVED)
    shutil.copytree(control / "filter/bench/out", copy / "filter/bench/out")
    return copy


def test_item_6(control: Path, capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== ITEM 6, a filter closed before the cleanup, and a refused second")
        copy = with_the_dll_of(control)
        (copy / "filter/bench/conftest.py").write_text(ALIVE, "utf-8")
        (copy / "filter/bench/freed_test.py").write_text(FREED, "utf-8")
        ended = scenarios(copy, "filter/bench/freed_test.py")
        assert (len(ended), any(ended.values())) == (2, False)
        print("\n== ITEM 6, open_existing gives None")
        swap(copy, SCENARIOS, IMPORT, NO_MAP)
        shown(copy)
        ended = scenarios(copy, SCENARIOS)
        assert len(ended) == 5
        assert all(each == ["failure"] for each in ended.values())
        print("\n== ITEM 6, the same with the files from before the fix")
        assert run(ROOT, "git", "fetch", "-q", "--depth=1", ORIGIN, BEFORE)[0] == 0
        old = ["filter/bench/bench.py", SCENARIOS]
        assert run(copy, "git", "checkout", BEFORE, "--", *old)[0] == 0
        swap(copy, SCENARIOS, IMPORT, NO_MAP)
        ended = scenarios(copy, SCENARIOS)
        assert all("error" in each for each in ended.values())


def step(copy: Path) -> str:
    lines = (copy / ".github/workflows/windows.yml").read_text("utf-8").splitlines()
    body = lines[lines.index("        run: |", lines.index(STEP)) + 1 :]
    kept = takewhile(lambda line: line.startswith(" " * 10), body)
    return "\n".join(line[10:] for line in kept)


def test_item_7(capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        copy = copy_of(PROVED)
        script = folder() / "step.ps1"
        last = "if ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }"
        text = f"$ErrorActionPreference = 'stop'\n{step(copy)}\n{last}\n"
        script.write_text(text, "utf-8")
        print(f"\n== ITEM 7, the step as the runner calls it\n{text}")
        source = copy / SCENARIOS
        whole = source.read_bytes()
        shell = ("pwsh", "-command", f". '{script}'")
        ended = {}

        def case(name: str, planted: bytes = whole, **more: str) -> None:
            print(f"\n== ITEM 7, {name}")
            source.write_bytes(planted)
            shown(copy)
            code, said = run(copy, *shell, **more)
            counted = [each for each in said.splitlines() if re.match(r"=+ .* in ", each)]
            ended[name] = (code, counted[-1].strip("= "))
            source.write_bytes(whole)

        case("as it is")
        case("nothing collected", PYTEST_ADDOPTS="-o python_files=test_*.py")
        case("all skipped", whole.replace(b'platform != "win32"', b'platform == "win32"'))
        one = f"def {CLOSED}".encode()
        case("one skipped", whole.replace(one, b'@pytest.mark.skip(reason="planted")\n' + one))
        case("one failed", whole + b"\n\ndef test_planted() -> None:\n    raise ValueError\n")
        print("\n== ITEM 7, the end of each case")
        for name, end in ended.items():
            print(name, end)
        assert ended.pop("as it is")[0] == 0
        assert len(ended) == 4
        assert all(code == 1 for code, _ in ended.values())


def test_item_8(capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        fell = {}

        def plant(name: str, wanted: str | None, change) -> None:
            print(f"\n== ITEM 8, {name}")
            copy = copy_of(PROVED)
            change(copy)
            shown(copy)
            ended = scenarios(built(copy))
            down = [each for each, bad in ended.items() if bad]
            fell[name] = (len(ended), down, wanted in down if wanted else bool(down))

        plant(
            "line 846 without SoltaPosses()",
            UNAWARE,
            lambda copy: swap_line(copy, 846, b"SoltaPosses();", b""),
        )
        for name, more in (
            ("bench_block says 0 frames", b"*frames = 0;"),
            ("bench_block says 2 frames", b"*frames = 2;"),
            ("bench_block says one frame more", b"*frames += 1;"),
        ):
            new = FRAMES + b"\n    " + more
            plant(name, None, lambda copy, new=new: swap(copy, BENCH, FRAMES, new))
        plant(
            "each block marked as silence",
            MUTED,
            lambda copy: swap(copy, BENCH, MARK, b"    return 1;"),
        )
        print("\n== ITEM 8, what fell with each plant")
        for name, end in fell.items():
            print(name, end)
        assert len(fell) == 5
        assert all(count == 5 and down for count, _, down in fell.values())
