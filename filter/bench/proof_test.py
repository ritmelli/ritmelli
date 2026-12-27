"""A throwaway proof, never merged: plants.py of the proof card, whole, on Windows."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

PROVED = "2d191ace027f5d633243183bebfa63b6ff628787"
ORIGIN = "https://github.com/ritmelli/ritmelli"
ROOT = Path(__file__).resolve().parents[2]
SHA256 = "d0322b62cf07cd8e297e1ef3ac51f86681c8ec59c51e02b9e58d5c9220076275"
PLANTS_PY = r'''import hashlib
import os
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
    "a cut that outlives the app": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0) {")],
    "a cut only with an effect on": [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0 && app_vivo && EfeitoMontado(a)) {")],
    "the tail of the old sound when the microphone opens again": [(OPENS_AGAIN, OPENS_AGAIN.replace("        EsqueceEfeito();\n", ""))],
    "the tail of the old sound when the app picks the microphone again": [(LEAVES, LEAVES.replace("            EsqueceEfeito();\n", ""))],
    "elsewhere, a cut": [(ELSEWHERE, f"        if (m_anel && !NoAlvo() && m_anel->sem_voz) {{ {MUTED_OUTPUT} }}\n{ELSEWHERE}")],
    "elsewhere, a place kept": [(LEAVES, LEAVES.replace("            SoltaVaga();\n", ""))],
    "a host that does not know its microphone stays out": [("(m_ep == 0 || alvo == m_ep)", "alvo == m_ep")],
    "a host that does not know its microphone acts with no pick": [("alvo != 0 && (m_ep == 0 || alvo == m_ep)", "(m_ep == 0 || alvo == m_ep)")],
    "one channel gets only the left of the music": [("const float m = 0.5f * (esq + dir);", "const float m = esq;")],
    "with no place, silence in place of the voice": [(NO_PLACE, NO_PLACE + "                ZeroMemory(destino, quadros * canais * sizeof(float));\n")],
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


def scenarios(copy: Path) -> tuple[int, str]:
    pytest = [sys.executable, "-m", "pytest", "filter/bench", "-q", "--tb=short"]
    env = {**os.environ, "PYTHONPATH": str(copy / "src")}
    ran = subprocess.run(pytest, cwd=copy, env=env, capture_output=True, encoding="utf-8", errors="replace")
    return ran.returncode, ran.stdout


def main() -> None:
    kept = shutil.ignore_patterns(".git", ".venv", "node_modules", "out", "__pycache__")
    for name in sys.argv[1:] or PLANTS:
        copy = Path(tempfile.mkdtemp()) / "copy"
        shutil.copytree(Path.cwd(), copy, ignore=kept)
        source = copy / "filter/apo/micfx.cpp"
        text = source.read_text("utf-8")
        for old, new in PLANTS[name]:
            assert text.count(old) == 1, (name, old)
            text = text.replace(old, new)
        source.write_text(text, "utf-8")
        expected = hashlib.sha256(text.encode()).digest()
        def verify():
            assert hashlib.sha256(source.read_text("utf-8").encode()).digest() == expected
        verify()
        build(copy)
        verify()
        code, said = scenarios(copy)
        verify()
        print(f"== {name}: {said.strip().splitlines()[-1]}", flush=True)
        for line in re.findall(r"^filter\S+:\d+: in test_.*$", said, re.MULTILINE):
            print(f"   {line}")
        if name == "as it is":
            assert code == 0 and "8 passed in " in said, said
        else:
            assert code == 1, said
            failed = re.findall(r"^FAILED filter/bench/host_test.py::(test_\w+)", said, re.MULTILINE)
            assert failed, said
            for test in failed:
                print(f"   FAILED {test}")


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


def run(where: Path, *command: str) -> tuple[int, str]:
    left_out = ("VIRTUAL_ENV", "PYTEST_CURRENT_TEST", "PYTEST_VERSION")
    env = {k: v for k, v in os.environ.items() if k not in left_out}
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
            print(line.encode("ascii", "backslashreplace").decode(), end="", flush=True)
            said.append(line)
    print(f"exit {child.returncode} in {time.monotonic() - began:.1f} s", flush=True)
    return child.returncode, "".join(said)


def test_the_plants(capfd: pytest.CaptureFixture[str]) -> None:
    folder = Path(tempfile.mkdtemp(prefix="proof-", dir=os.environ["RUNNER_TEMP"]))
    clone, script = folder / "clone", folder / "scripts" / "plants.py"
    script.parent.mkdir()
    script.write_bytes(PLANTS_PY.encode())
    assert hashlib.sha256(script.read_bytes()).hexdigest() == SHA256
    with capfd.disabled():
        print(f"\n== PLANTS.PY, sha256 {SHA256}, with no name after it")
        for command in (
            ("git", "fetch", "-q", "--depth=1", ORIGIN, PROVED),
            ("git", "worktree", "add", "-q", "--detach", str(clone), PROVED),
        ):
            assert run(ROOT, *command)[0] == 0
        assert run(clone, "git", "rev-parse", "HEAD")[1].strip() == PROVED
        assert run(clone, "uv", "sync", "--locked", "-q")[0] == 0
        code, said = run(clone, "uv", "run", "python", str(script))
        assert run(clone, "git", "status", "--short") == (0, "")
    whole, *plants = re.split(r"^== ", said, flags=re.MULTILINE)[1:]
    host = "   FAILED test_"
    assert (code, len(plants)) == (0, 25)
    assert whole.startswith("as it is: 8 passed in ")
    assert [each for each in plants if host not in each] == []
