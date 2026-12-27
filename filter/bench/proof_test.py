"""A throwaway proof, never merged: the filter bench on a Windows runner."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

PROVED = "db986b814280cbf707c4a6a9044de55047c276f3"
ORIGIN = "https://github.com/ritmelli/ritmelli"
ROOT = Path(__file__).resolve().parents[2]
RUNS = 20
SHA256 = "c5fdf010482f706f4c1b15b19ffc963276f5d49826fc74e67a37d4644cbebbaf"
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
MUSIC_RIGHT = "            dir = Finito(dir) * ganho;\n"
VENDOR = "        m_rt->APOProcess(nIn, ppIn, nOut, ppOut);\n        if (!m_musica"
INPUT = "(float*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount"
MUTED_INPUT = "ZeroMemory((void*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount * m_canais * 4);"
MUTED_OUTPUT = "ZeroMemory((void*)ppOut[0]->pBuffer, ppOut[0]->u32ValidFrameCount * m_canais * 4);"
ELSEWHERE = "        if (!NoAlvo()) {\n            if (m_pista"
LEAVES = "            SoltaVaga();\n            SoltaPosses();\n            EsqueceEfeito();\n            m_pista = false;\n            return;\n"
OPENS_AGAIN = "        m_arena_bytes = m_mem ? arena : 0;\n        EsqueceEfeito();\n"
SLOT = "            SoltaVaga();\n            return false;\n        }\n        const bool fx"
NO_PLACE = "            PegaAnel();\n            if (m_vaga < 0) {\n"
EFFECT_ON = " && a->preset_feito == seq && a->preset_erro == voz::OK;"
LACKED = ("IApoAcousticEchoCancellation2) && m_aec2", "IAudioSystemEffects2)) && m_fx2", "IAudioSystemEffects3) && m_fx3", "IApoAuxiliaryInputConfiguration) && m_aux", "IApoAuxiliaryInputRT) && m_auxrt", "IAudioProcessingObjectNotifications) && m_notif")
PLANTS = {
    "as it is": [],
    "the cut before the voice effect": [(CUT, ""), (VOICE_EFFECT, CUT + VOICE_EFFECT)],
    "the cut before the vendor effect": [(CUT, ""), (VENDOR, f"        if (NoAlvo() && m_anel->sem_voz) {{ {MUTED_INPUT} }}\n{VENDOR}")],
    "no cut": [(CUT, "")],
    "the vendor effect twice on a block": [(VENDOR, VENDOR.splitlines(keepends=True)[0] + VENDOR)],
    "the music before the vendor effect": [(MUSIC, ""), (VENDOR, f"        if (m_musica && NoAlvo()) {{ SomaDoAnel({INPUT}, m_canais, (int64_t)GetTickCount64()); }}\n{VENDOR}")],
    "no voice track": [(VOICE_TRACK, "")],
    "the voice track after the cut": [(VOICE_TRACK, ""), (CUT, CUT + VOICE_TRACK)],
    "the voice track only with a preset": [(VOICE_TRACK, VOICE_TRACK.replace("PistaDaVoz(destino, quadros, m_canais, agora)", "(a->preset_n != 0 && PistaDaVoz(destino, quadros, m_canais, agora))"))],
    "the result of the voice track not kept": [(VOICE_TRACK, VOICE_TRACK.replace("som = PistaDaVoz(destino, quadros, m_canais, agora) || som;", "PistaDaVoz(destino, quadros, m_canais, agora);"))],
    "the voice track not read while muted": [(VOICE_TRACK, VOICE_TRACK.replace("PistaDaVoz(destino, quadros, m_canais, agora)", "(a->sem_voz != 0 && app_vivo ? a->pista_ligada != 0 : PistaDaVoz(destino, quadros, m_canais, agora))"))],
    "a cut that outlives the app": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0) {")],
    "a cut only with an effect on": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0 && app_vivo && EfeitoMontado(a)) {")],
    "a cut only when something was added": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0 && app_vivo && som) {")],
    "a cut only with two channels": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0 && app_vivo && m_canais == 2) {")],
    "a cut only at 48 kHz": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0 && app_vivo && m_taxa == 48000.0) {")],
    "the tail of the old sound when the microphone opens again": [(OPENS_AGAIN, OPENS_AGAIN.replace("        EsqueceEfeito();\n", ""))],
    "the tail of the old sound when the app picks the microphone again": [(LEAVES, LEAVES.replace("            EsqueceEfeito();\n", ""))],
    "elsewhere, a cut": [(ELSEWHERE, f"        if (m_anel && !NoAlvo() && m_anel->sem_voz) {{ {MUTED_OUTPUT} }}\n{ELSEWHERE}")],
    "elsewhere, a place kept": [(LEAVES, LEAVES.replace("            SoltaVaga();\n", ""))],
    "a host that does not know its microphone stays out": [("(m_ep == 0 || alvo == m_ep)", "alvo == m_ep")],
    "a host that does not know its microphone acts with no pick": [("alvo != 0 && (m_ep == 0 || alvo == m_ep)", "(m_ep == 0 || alvo == m_ep)")],
    "one channel gets only the left of the music": [("const float m = 0.5f * (esq + dir);", "const float m = esq;")],
    "the right of the music with no resampler": [(MUSIC_RIGHT, MUSIC_RIGHT + "            dir = a->dados[(m_rs.pos & (MICFX_QUADROS - 1)) * 2 + 1] * ganho;\n")],
    "with no place, silence in place of the voice": [(NO_PLACE, NO_PLACE + "                ZeroMemory(destino, quadros * canais * sizeof(float));\n")],
    "a voice-only filter takes a place": [("m_anel && (m_so_voz || !NoAlvo())", "m_anel && !NoAlvo()")],
    "a voice-only filter keeps its place inside a block": [(SLOT, SLOT.replace("            SoltaVaga();\n", ""))],
    "a voice-only filter whose cut outlives the app": [("a->sem_voz != 0 && app_vivo && !EfeitoMontado(a)", "a->sem_voz != 0 && !EfeitoMontado(a)")],
    "an unanswered preset is an effect that is on": [(EFFECT_ON, " && (seq || true) && a->preset_erro == voz::OK;")],
    "a refused preset is an effect that is on": [(EFFECT_ON, " && a->preset_feito == seq;")],
    "a refused preset silences the host": [(VOICE_TRACK, "        if (a->preset_erro != voz::OK) { ZeroMemory(destino, amostras * sizeof(float)); }\n" + VOICE_TRACK)],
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
    pytest.mark.timeout(450),
]


def run(where: Path, *command: str, quiet: bool = False) -> tuple[int, str, float]:
    left_out = ("VIRTUAL_ENV", "PYTEST_CURRENT_TEST", "PYTEST_VERSION")
    env = {k: v for k, v in os.environ.items() if k not in left_out}
    if not quiet:
        print(f"$ {' '.join(command)}", flush=True)
    began = time.monotonic()
    said: list[str] = []
    with subprocess.Popen(
        command,
        cwd=where,
        env=env | {"PYTHONUNBUFFERED": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="backslashreplace",
    ) as child:
        assert child.stdout
        for line in child.stdout:
            if not quiet:
                print(line.encode("ascii", "backslashreplace").decode(), end="")
                sys.stdout.flush()
            said.append(line)
    took = time.monotonic() - began
    if not quiet:
        print(f"exit {child.returncode} in {took:.1f} s", flush=True)
    return child.returncode, "".join(said), took


@pytest.fixture(scope="module")
def clone() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="proof-", dir=os.environ["RUNNER_TEMP"]))
    into = folder / "clone"
    assert run(ROOT, "git", "fetch", "-q", "--depth=1", ORIGIN, PROVED)[0] == 0
    assert run(ROOT, "git", "worktree", "add", "--detach", str(into), PROVED)[0] == 0
    assert run(into, "git", "rev-parse", "HEAD")[1].strip() == PROVED
    assert not (into / "filter" / "bench" / "proof_test.py").exists()
    assert run(into, "uv", "sync", "--locked", "-q")[0] == 0
    return into


def test_the_plants(clone: Path, capfd: pytest.CaptureFixture[str]) -> None:
    script = clone.parent / "scripts" / "plants.py"
    script.parent.mkdir()
    script.write_bytes(PLANTS_PY.encode())
    assert hashlib.sha256(script.read_bytes()).hexdigest() == SHA256
    with capfd.disabled():
        print(f"\n== PLANTS.PY, sha256 {SHA256}, with no name after it")
        assert run(clone, "git", "rev-parse", "HEAD")[1].strip() == PROVED
        code, said, _ = run(clone, "uv", "run", "python", str(script))
        assert run(clone, "git", "status", "--short")[:2] == (0, "")
    whole, *plants = re.split(r"^== ", said, flags=re.MULTILINE)[1:]
    host = "FAILED filter/bench/host_test.py::"
    assert (code, len(plants)) == (0, 32)
    assert whole.startswith("as it is: 8 passed in ")
    assert [each for each in plants if host not in each] == []


def test_the_scenarios_in_a_row(clone: Path, capfd: pytest.CaptureFixture[str]) -> None:
    report = clone.parent / "report.xml"
    passed = 0
    whole: list[float] = []
    inside: list[float] = []
    each: dict[str, list[float]] = {}
    with capfd.disabled():
        print("\n== THE BUILD, of the head alone")
        assert run(clone, "pwsh", "-File", "filter/bench/build.ps1")[0] == 0
        print(f"\n== {RUNS} RUNS IN A ROW")
        for turn in range(1, RUNS + 1):
            report.unlink(missing_ok=True)
            asked = ("uv", "run", "--locked", "pytest", "filter/bench")
            code, said, took = run(clone, *asked, f"--junitxml={report}", quiet=True)
            last = said.strip().splitlines()[-1].strip("= ")
            right = code == 0 and last.startswith("8 passed in ")
            passed += right
            whole.append(took)
            print(f"run {turn}: exit {code}, {last}, {took:.2f} s with uv", flush=True)
            if not right:
                print(said.encode("ascii", "backslashreplace").decode(), flush=True)
            if report.exists():
                suite = next(ET.parse(report).getroot().iter("testsuite"))
                inside.append(float(suite.attrib["time"]))
                for case in suite.iter("testcase"):
                    spent = float(case.attrib["time"])
                    each.setdefault(case.attrib["name"], []).append(spent)
        print(f"passed: {passed} of {RUNS}")
        print(f"slowest: {max(inside):.2f} s in pytest, {max(whole):.2f} s with uv")
        for name, spent in each.items():
            print(f"{name}: slowest {max(spent):.3f} s")
        slowest = max(each, key=lambda name: max(each[name]))
        print(f"slowest scenario: {slowest}, {max(each[slowest]):.3f} s")
    assert passed == RUNS
