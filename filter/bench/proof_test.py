"""A throwaway proof, never merged: the filter bench on a Windows runner."""

import hashlib
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

PROVED = "c9e4725181aa03e1229ea698e55802b8bc87a7fd"
ORIGIN = "https://github.com/ritmelli/ritmelli"
ROOT = Path(__file__).resolve().parents[2]
RUNS = 20
LISTED = (
    "import sys; sys.path.insert(0, 'tools/mutation'); from pathlib import Path; "
    "import mutate; print(*mutate.changed(Path.cwd(), sys.argv[1]))"
)
TOOLS = r"""@echo off
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -find VC\Auxiliary\Build\vcvars64.bat`) do call "%%i" >nul
echo tools %VCToolsVersion% sdk %WindowsSDKVersion%
cl 2>&1 | findstr Version
"""
SHA256 = "92ae3d89850e22d0c950e15d7c9e1bbe81d126cf956c2c752a38f7ac3b25cb7c"
PLANTS_PY = r'''import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CUT = """        if (a->sem_voz != 0 && app_vivo) {  // a voz cortada: depois do efeito, que segue voltando ao app em voz_fx
            ZeroMemory(destino, amostras * sizeof(float));
        }
"""
VOICE_EFFECT = "        bool som = Efeito(a, destino, quadros, m_canais, app_vivo, Pega(&a->fx_dono, &a->fx_batida, agora));\n"
VOICE_TRACK = "        som = PistaDaVoz(destino, quadros, m_canais, agora) || som;  // no lugar do que saiu do fabricante\n"
MUSIC = "        som = SomaDoAnel(destino, quadros, m_canais, agora) || som;\n"
VENDOR = "        m_rt->APOProcess(nIn, ppIn, nOut, ppOut);\n        if (!m_musica"
INPUT = "(float*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount"
MUTED_INPUT = "ZeroMemory((void*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount * m_canais * 4);"
MUTED_OUTPUT = "ZeroMemory((void*)ppOut[0]->pBuffer, ppOut[0]->u32ValidFrameCount * m_canais * 4);"
ELSEWHERE = "        if (!NoAlvo()) {\n            if (m_pista"
LEAVES = "            SoltaVaga();\n            SoltaPosses();\n            EsqueceEfeito();\n            m_pista = false;\n            return;\n"
SLOT = "            SoltaVaga();\n            return false;\n        }\n        const bool fx"
EFFECT_ON = " && a->preset_feito == seq && a->preset_erro == voz::OK;"
LACKED = ("IApoAcousticEchoCancellation2) && m_aec2", "IAudioSystemEffects2)) && m_fx2", "IAudioSystemEffects3) && m_fx3", "IApoAuxiliaryInputConfiguration) && m_aux", "IApoAuxiliaryInputRT) && m_auxrt", "IAudioProcessingObjectNotifications) && m_notif")
PLANTS = {
    "as it is": [],
    "the cut before the voice effect": [(CUT, ""), (VOICE_EFFECT, CUT + VOICE_EFFECT)],
    "the cut before the vendor effect": [(CUT, ""), (VENDOR, f"        if (NoAlvo() && m_anel->sem_voz) {{ {MUTED_INPUT} }}\n{VENDOR}")],
    "no cut": [(CUT, "")],
    "the music before the vendor effect": [(MUSIC, ""), (VENDOR, f"        if (m_musica && NoAlvo()) {{ SomaDoAnel({INPUT}, m_canais, (int64_t)GetTickCount64()); }}\n{VENDOR}")],
    "no voice track": [(VOICE_TRACK, "")],
    "the voice track after the cut": [(VOICE_TRACK, ""), (CUT, CUT + VOICE_TRACK)],
    "a cut that outlives the app": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0) {")],
    "elsewhere, a cut": [(ELSEWHERE, f"        if (m_anel && !NoAlvo() && m_anel->sem_voz) {{ {MUTED_OUTPUT} }}\n{ELSEWHERE}")],
    "elsewhere, a place kept": [(LEAVES, LEAVES.replace("            SoltaVaga();\n", ""))],
    "a host that does not know its microphone stays out": [("(m_ep == 0 || alvo == m_ep)", "alvo == m_ep")],
    "a voice-only filter takes a place": [("m_anel && (m_so_voz || !NoAlvo())", "m_anel && !NoAlvo()")],
    "a voice-only filter keeps its place inside a block": [(SLOT, SLOT.replace("            SoltaVaga();\n", ""))],
    "a voice-only filter whose cut outlives the app": [("a->sem_voz != 0 && app_vivo && !EfeitoMontado(a)", "a->sem_voz != 0 && !EfeitoMontado(a)")],
    "an unanswered preset is an effect that is on": [(EFFECT_ON, " && (seq || true) && a->preset_erro == voz::OK;")],
    "a refused preset is an effect that is on": [(EFFECT_ON, " && a->preset_feito == seq;")],
    "the interfaces the vendor lacks": [(each, each.split(" && ")[0]) for each in LACKED],
    "one reference to the vendor kept": [("m_auxrt, m_notif, m_hospedado};", "m_auxrt, m_notif};")],
}


def build(copy: Path) -> None:
    subprocess.run(["pwsh", "-File", "filter/bench/build.ps1"], cwd=copy, check=True, capture_output=True)


def scenarios(copy: Path) -> str:
    pytest = [sys.executable, "-m", "pytest", "filter/bench", "-q", "--tb=short"]
    env = {**os.environ, "PYTHONPATH": str(copy / "src")}
    return subprocess.run(pytest, cwd=copy, env=env, capture_output=True, encoding="utf-8", errors="replace").stdout


def main() -> None:
    kept = shutil.ignore_patterns(".git", ".venv", "node_modules", "out", "__pycache__")
    for name in sys.argv[1:] or PLANTS:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            copy = Path(folder) / "copy"
            shutil.copytree(Path.cwd(), copy, ignore=kept)
            source = copy / "filter/apo/micfx.cpp"
            text = source.read_text("utf-8")
            for old, new in PLANTS[name]:
                assert text.count(old) == 1, (name, old)
                text = text.replace(old, new)
            source.write_text(text, "utf-8")
            build(copy)
            said = scenarios(copy)
        print(f"== {name}: {said.strip().splitlines()[-1]}")
        for line in re.findall(r"^(?:FAILED .*|filter\S+:\d+: in test_.*)$", said, re.MULTILINE):
            print(f"   {line[:200]}")


if __name__ == "__main__":
    main()
'''

pytestmark = [
    pytest.mark.skipif(
        sys.platform != "win32" or os.environ.get("GITHUB_JOB") != "filter",
        reason="only the job Windows filter runs it",
    ),
    pytest.mark.timeout(480),
]


def environment(**more: str) -> dict[str, str]:
    left_out = ("VIRTUAL_ENV", "PYTEST_CURRENT_TEST", "PYTEST_VERSION")
    return {k: v for k, v in os.environ.items() if k not in left_out} | more


def run(where: Path, *command: str, quiet: bool = False) -> tuple[int, str, float]:
    began = time.monotonic()
    done = subprocess.run(
        command,
        cwd=where,
        env=environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    took = time.monotonic() - began
    said = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout)
    said = said.encode("ascii", "backslashreplace").decode()
    if not quiet or done.returncode:
        print(f"$ {' '.join(command)}\n{said}exit {done.returncode} in {took:.1f} s")
        sys.stdout.flush()
    return done.returncode, said, took


def folder() -> Path:
    return Path(tempfile.mkdtemp(prefix="proof-", dir=os.environ["RUNNER_TEMP"]))


@pytest.fixture(scope="module")
def clone() -> Path:
    into = folder() / "clone"
    assert run(ROOT, "git", "fetch", "-q", "--depth=1", ORIGIN, PROVED)[0] == 0
    assert run(ROOT, "git", "worktree", "add", "--detach", str(into), PROVED)[0] == 0
    assert run(into, "git", "rev-parse", "HEAD")[1].strip() == PROVED
    assert run(into, "uv", "sync", "--locked", "-q")[0] == 0
    return into


def test_what_the_mutation_reads(capfd: pytest.CaptureFixture[str]) -> None:
    with capfd.disabled():
        print("\n== THE FILES THE MUTATION CHANGES, by this merge with the base")
        code, said, _ = run(ROOT, "uv", "run", "python", "-c", LISTED, "HEAD^1")
        assert (code, said.split()[-1]) == (0, "filter/bench/bench.py")


def test_the_scenarios_in_a_row(
    clone: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    with capfd.disabled():
        print("\n== THE BUILD, of the head alone")
        tools = folder() / "tools.bat"
        tools.write_text(TOOLS, "ascii")
        run(clone, "cmd", "/d", "/c", str(tools))
        assert run(clone, "pwsh", "-File", "filter/bench/build.ps1")[0] == 0
        print(f"\n== {RUNS} RUNS IN A ROW")
        report = clone.parent / "report.xml"
        passed = 0
        whole: list[float] = []
        inside: list[float] = []
        each: dict[str, list[float]] = {}
        for turn in range(1, RUNS + 1):
            report.unlink(missing_ok=True)
            asked = ("uv", "run", "--locked", "pytest", "filter/bench")
            code, said, took = run(clone, *asked, f"--junitxml={report}", quiet=True)
            last = said.strip().splitlines()[-1].strip("= ")
            passed += code == 0 and last.startswith("8 passed in ")
            whole.append(took)
            print(f"run {turn}: exit {code}, {last}, {took:.2f} s with uv", flush=True)
            if report.exists():
                suite = next(ET.parse(report).getroot().iter("testsuite"))
                inside.append(float(suite.attrib["time"]))
                for case in suite.iter("testcase"):
                    spent = float(case.attrib["time"])
                    each.setdefault(case.attrib["name"], []).append(spent)
        print(f"passed: {passed} of {RUNS}")
        print(f"slowest: {max(inside):.2f} s in pytest, {max(whole):.2f} s with uv")
        for name, spent in each.items():
            middle = statistics.median(spent)
            print(f"{name}: median {middle:.3f} s, slowest {max(spent):.3f} s")
        assert passed == RUNS


def test_the_plants(clone: Path, capfd: pytest.CaptureFixture[str]) -> None:
    assert hashlib.sha256(PLANTS_PY.encode()).hexdigest() == SHA256
    script = folder() / "plants.py"
    script.write_bytes(PLANTS_PY.encode())
    with capfd.disabled():
        print(f"\n== PLANTS.PY, sha256 {SHA256}, with no name after it", flush=True)
        began = time.monotonic()
        ended: list[tuple[float, str]] = []
        said: list[str] = []
        with subprocess.Popen(
            ("uv", "run", "python", str(script)),
            cwd=clone,
            env=environment(PYTHONUNBUFFERED="1"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="backslashreplace",
        ) as plants:
            assert plants.stdout
            for line in plants.stdout:
                print(line.encode("ascii", "backslashreplace").decode(), end="")
                sys.stdout.flush()
                said.append(line)
                if line.startswith("== "):
                    ended.append((time.monotonic() - began, line.strip()))
        print(f"exit {plants.returncode} in {time.monotonic() - began:.1f} s")
        print("\n== WHEN EACH PLANT ENDED")
        for at, line in ended:
            print(f"{at:6.1f} s {line}")
        run(clone, "git", "status", "--short")
        fell = "".join(said).split("\n== ")
        assert (plants.returncode, len(ended), len(fell)) == (0, 18, 18)
        assert "as it is: 8 passed in " in fell[0]
        host = "FAILED filter/bench/host_test.py::"
        assert [each for each in fell[1:] if host not in each] == []
