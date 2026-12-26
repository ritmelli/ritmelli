import hashlib
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

PROVED = "ff9e921a209e3fe7cc54972ec696eb83c941a917"
V070 = "8cacd23cfb395817b8eb3d4b39fd65300fa876a2"
ORIGIN = "https://github.com/ritmelli/ritmelli"
ROOT = Path(__file__).resolve().parents[2]
WANTED = "test_a_filter_that_does_not_know_its_microphone_writes_for_any_target"
OLD = b"if (alvo == 0 || (m_ep != 0 && alvo != m_ep))"
NEW = b"if (alvo == 0 || alvo != m_ep)"

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL"),
    pytest.mark.timeout(270),
]


def run(where: Path, *command: str) -> tuple[int, str]:
    done = subprocess.run(
        command,
        cwd=where,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    print(f"$ {' '.join(command)}\n{done.stdout}exit {done.returncode}", flush=True)
    return done.returncode, done.stdout


def copy_of(commit: str, into: Path) -> Path:
    assert run(ROOT, "git", "worktree", "add", "--detach", str(into), commit)[0] == 0
    assert run(into, "git", "rev-parse", "HEAD")[1].strip() == commit
    return into


def bench_tests(copy: Path, report: Path) -> tuple[int, dict[str, bool]]:
    assert run(copy, "pwsh", "-NoProfile", "-File", r"filter\bench\build.ps1")[0] == 0
    tests = ["-m", "pytest", "-v", "filter/bench", f"--junitxml={report}"]
    code, _ = run(copy, sys.executable, *tests)
    cases = ET.parse(report).getroot().iter("testcase")
    return code, {c.attrib["name"]: c.find("failure") is None for c in cases}


def test_item_3(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== ITEM 3")
        head = copy_of(PROVED, tmp_path / "head")
        assert run(ROOT, "git", "fetch", "-q", "--depth=1", ORIGIN, V070)[0] == 0
        old = copy_of(V070, tmp_path / "v070")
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


def test_item_5(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== ITEM 5, the control: a copy of the head as it is")
        control = copy_of(PROVED, tmp_path / "control")
        code, passed = bench_tests(control, tmp_path / "control.xml")
        assert (code, len(passed), all(passed.values())) == (0, 4, True)
        print("\n== ITEM 5, the plant: line 841 asks for the hash")
        plant = copy_of(PROVED, tmp_path / "plant")
        source = plant / "filter" / "apo" / "micfx.cpp"
        lines = source.read_bytes().split(b"\n")
        assert lines[840].count(OLD) == 1
        lines[840] = lines[840].replace(OLD, NEW)
        source.write_bytes(b"\n".join(lines))
        run(plant, "git", "--no-pager", "diff", "-U0")
        code, passed = bench_tests(plant, tmp_path / "plant.xml")
        print("plant:", code, passed)
        assert code == 1
        assert passed[WANTED] is False
