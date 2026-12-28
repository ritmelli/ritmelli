import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

BASE = "dc2a13690aa9dcb25e379b4ee3f8c1587f309d33"
HERE = Path("filter/bench/plants_test.py")
SEQUENCE = "test_the_vendor_runs_and_then_come_the_voice_effect_the_mute_and_the_music"
VOICE_ONLY = "test_a_voice_only_filter_gives_the_app_the_raw_voice_and_leaves_the_rest_to_the_host"
HOST = "test_a_host_passes_for_its_vendor_lets_go_of_it_and_adds_nothing_elsewhere"
CUT = """        if (a->sem_voz != 0 && app_vivo) {  // a voz cortada: depois do efeito, que segue voltando ao app em voz_fx
            ZeroMemory(destino, amostras * sizeof(float));
        }
"""
VOICE_EFFECT = "        bool som = Efeito(a, destino, quadros, m_canais, app_vivo, Pega(&a->fx_dono, &a->fx_batida, agora));\n"
VOICE_TRACK = "        som = PistaDaVoz(destino, quadros, m_canais, agora) || som;  // no lugar do que saiu do fabricante\n"
MUSIC = "        som = SomaDoAnel(destino, quadros, m_canais, agora) || som;\n"
VENDOR = "        m_rt->APOProcess(nIn, ppIn, nOut, ppOut);\n        if (!m_musica"
INPUT = "(float*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount"
MUTED_INPUT = (
    "ZeroMemory((void*)ppIn[0]->pBuffer, ppIn[0]->u32ValidFrameCount * m_canais * 4);"
)
MUTED_OUTPUT = (
    "ZeroMemory((void*)ppOut[0]->pBuffer, ppOut[0]->u32ValidFrameCount * m_canais * 4);"
)
ELSEWHERE = "        if (!NoAlvo()) {\n            if (m_pista"
LEAVES = "            SoltaVaga();\n            SoltaPosses();\n            EsqueceEfeito();\n            m_pista = false;\n            return;\n"
OPENS_AGAIN = "        m_arena_bytes = m_mem ? arena : 0;\n        EsqueceEfeito();\n"
SLOT = "            SoltaVaga();\n            return false;\n        }\n        const bool fx"
NO_PLACE = "            PegaAnel();\n            if (m_vaga < 0) {\n"
EFFECT_ON = " && a->preset_feito == seq && a->preset_erro == voz::OK;"
LACKED = (
    "IApoAcousticEchoCancellation2) && m_aec2",
    "IAudioSystemEffects2)) && m_fx2",
    "IAudioSystemEffects3) && m_fx3",
    "IApoAuxiliaryInputConfiguration) && m_aux",
    "IApoAuxiliaryInputRT) && m_auxrt",
    "IAudioProcessingObjectNotifications) && m_notif",
)
SILENCE = """        if (silencio) {  // marcado em silencio, o buffer pode ter qualquer coisa
            ZeroMemory(destino, amostras * sizeof(float));
        }
"""
STARTUP = "no right channel during resampler startup"
RIGHT = "                    dir += (double)a[1] * c[k];\n"
END = "                }\n            }\n            poe(i, (float)esq, (float)dir);"
MONO = "const float m = 0.5f * (esq + dir);"
PLANTS: dict[str, tuple[str | None, list[tuple[str, str]]]] = {
    "as it is": (None, []),
    "the cut before the voice effect": (
        SEQUENCE,
        [(CUT, ""), (VOICE_EFFECT, CUT + VOICE_EFFECT)],
    ),
    "the cut before the vendor effect": (
        SEQUENCE,
        [
            (CUT, ""),
            (
                VENDOR,
                f"        if (NoAlvo() && m_anel->sem_voz) {{ {MUTED_INPUT} }}\n{VENDOR}",
            ),
        ],
    ),
    "no cut": (SEQUENCE, [(CUT, "")]),
    "the vendor effect twice on a block": (
        SEQUENCE,
        [(VENDOR, VENDOR.splitlines(keepends=True)[0] + VENDOR)],
    ),
    "the music before the vendor effect": (
        SEQUENCE,
        [
            (MUSIC, ""),
            (
                VENDOR,
                f"        if (m_musica && NoAlvo()) {{ SomaDoAnel({INPUT}, m_canais, (int64_t)GetTickCount64()); }}\n{VENDOR}",
            ),
        ],
    ),
    "no voice track": (SEQUENCE, [(VOICE_TRACK, "")]),
    "the voice track after the cut": (
        SEQUENCE,
        [(VOICE_TRACK, ""), (CUT, CUT + VOICE_TRACK)],
    ),
    "the voice track only with a preset": (
        SEQUENCE,
        [
            (
                VOICE_TRACK,
                VOICE_TRACK.replace(
                    "PistaDaVoz(destino, quadros, m_canais, agora)",
                    "(a->preset_n != 0 && PistaDaVoz(destino, quadros, m_canais, agora))",
                ),
            )
        ],
    ),
    "a cut that outlives the app": (
        SEQUENCE,
        [("if (a->sem_voz != 0 && app_vivo) {", "if (a->sem_voz != 0) {")],
    ),
    "a cut only with an effect on": (
        SEQUENCE,
        [
            (
                "if (a->sem_voz != 0 && app_vivo) {",
                "if (a->sem_voz != 0 && app_vivo && EfeitoMontado(a)) {",
            )
        ],
    ),
    "the tail of the old sound when the microphone opens again": (
        SEQUENCE,
        [(OPENS_AGAIN, OPENS_AGAIN.replace("        EsqueceEfeito();\n", ""))],
    ),
    "the tail of the old sound when the app picks the microphone again": (
        HOST,
        [(LEAVES, LEAVES.replace("            EsqueceEfeito();\n", ""))],
    ),
    "elsewhere, a cut": (
        HOST,
        [
            (
                ELSEWHERE,
                f"        if (m_anel && !NoAlvo() && m_anel->sem_voz) {{ {MUTED_OUTPUT} }}\n{ELSEWHERE}",
            )
        ],
    ),
    "elsewhere, a place kept": (
        HOST,
        [(LEAVES, LEAVES.replace("            SoltaVaga();\n", ""))],
    ),
    "a host that does not know its microphone stays out": (
        HOST,
        [("(m_ep == 0 || alvo == m_ep)", "alvo == m_ep")],
    ),
    "a host that does not know its microphone acts with no pick": (
        HOST,
        [("alvo != 0 && (m_ep == 0 || alvo == m_ep)", "(m_ep == 0 || alvo == m_ep)")],
    ),
    "an unknown microphone marks the mix silent": (
        HOST,
        [
            (
                "out->u32BufferFlags = BUFFER_VALID;",
                "out->u32BufferFlags = m_ep == 0 ? BUFFER_SILENT : BUFFER_VALID;",
            )
        ],
    ),
    "one channel gets only the left of the music": (
        HOST,
        [(MONO, "const float m = esq;")],
    ),
    "half of the left channel and no right channel": (
        HOST,
        [(MONO, "const float m = 0.5f * esq;")],
    ),
    "with no place, silence in place of the voice": (
        SEQUENCE,
        [
            (
                NO_PLACE,
                NO_PLACE
                + "                ZeroMemory(destino, quadros * canais * sizeof(float));\n",
            )
        ],
    ),
    "a voice-only filter takes a place": (
        VOICE_ONLY,
        [("m_anel && (m_so_voz || !NoAlvo())", "m_anel && !NoAlvo()")],
    ),
    "a voice-only filter keeps its place inside a block": (
        VOICE_ONLY,
        [(SLOT, SLOT.replace("            SoltaVaga();\n", ""))],
    ),
    "a voice-only filter whose cut outlives the app": (
        VOICE_ONLY,
        [
            (
                "a->sem_voz != 0 && app_vivo && !EfeitoMontado(a)",
                "a->sem_voz != 0 && !EfeitoMontado(a)",
            )
        ],
    ),
    "an unanswered preset is an effect that is on": (
        VOICE_ONLY,
        [(EFFECT_ON, " && (seq || true) && a->preset_erro == voz::OK;")],
    ),
    "a refused preset is an effect that is on": (
        VOICE_ONLY,
        [(EFFECT_ON, " && a->preset_feito == seq;")],
    ),
    "clear a silent input after conversion": (
        SEQUENCE,
        [(SILENCE, ""), (VOICE_TRACK, VOICE_TRACK + SILENCE)],
    ),
    "drop the right channel on opposite signs": (
        VOICE_ONLY,
        [(MONO, "if (esq * dir < 0) dir = 0; " + MONO)],
    ),
    STARTUP: (VOICE_ONLY, [(RIGHT + END, END)]),
    "the interfaces the vendor lacks": (
        HOST,
        [(each, each.split(" && ")[0]) for each in LACKED],
    ),
    "one reference to the vendor kept": (
        HOST,
        [("m_auxrt, m_notif, m_hospedado};", "m_auxrt, m_notif};")],
    ),
}

FRAMES = {
    "an unknown microphone marks the mix silent": "65: in check_mono_mix",
    "one channel gets only the left of the music": "67: in check_mono_mix",
    "half of the left channel and no right channel": "68: in check_mono_mix",
    "clear a silent input after conversion": f"113: in {SEQUENCE}",
    "drop the right channel on opposite signs": f"150: in {VOICE_ONLY}",
    STARTUP: f"150: in {VOICE_ONLY}",
}


def prepare(copy: Path, name: str) -> tuple[Path, bytes]:
    ignore = shutil.ignore_patterns(
        HERE.name, "out", "saida", "__pycache__", ".pytest_cache"
    )
    shutil.copytree("filter", copy / "filter", ignore=ignore)
    for file in ("pytest.ini", "conftest.py"):
        shutil.copy2(file, copy)
    source = copy / "filter/apo" / ("reamostra.h" if name == STARTUP else "micfx.cpp")
    original = source.read_bytes()
    changed = original
    for old, new in PLANTS[name][1]:
        assert changed.count(old.encode()) == 1, (name, old)
        changed = changed.replace(old.encode(), new.encode())
    assert (changed == original) == (name == "as it is")
    if changed != original:
        source.write_bytes(changed)
    return source, changed


def run(copy: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=copy,
        env={**os.environ, "PYTHONPATH": str(Path("src").resolve())},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )


def evidence(name: str, copy: Path, result: subprocess.CompletedProcess[str]) -> str:
    log = result.stdout
    assert (copy / "report.xml").is_file(), log
    report = ET.parse(copy / "report.xml")
    cases = report.findall(".//testcase")
    assert len({c.attrib["name"] for c in cases}) == 8 and not report.findall(
        ".//skipped"
    ), log
    summary = log.strip().splitlines()[-1]
    expected = PLANTS[name][0]
    if expected is None:
        assert result.returncode == 0 and summary.startswith("8 passed in "), log
        return f"{name} | {summary}"
    failures = {
        case.attrib["name"]: failure.text or ""
        for case in cases
        for failure in case.findall("failure")
    }
    assert result.returncode == 1 and expected in failures, log
    trace = failures[expected].replace("\\", "/")
    assert re.search(r"(?m)^E\s+(?:AssertionError\b|assert )", trace), log
    frames = re.findall(r"host_test\.py:\d+: in \w+", trace)
    assert any(frame.endswith("in " + expected) for frame in frames), log
    if name in FRAMES:
        assert "host_test.py:" + FRAMES[name] in frames, log
    return f"{name} | {summary} | FAILED {expected} | {', '.join(frames)}"


def check(name: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        source, wanted = prepare(copy, name)
        assert source.read_bytes() == wanted
        built = run(copy, ["pwsh", "-NoProfile", "-File", "filter/bench/build.ps1"])
        assert (
            built.returncode == 0 and (copy / "filter/bench/out/bench.dll").is_file()
        ), built.stdout
        assert source.read_bytes() == wanted
        result = run(
            copy,
            [
                sys.executable,
                "-m",
                "pytest",
                "filter/bench",
                "-q",
                "--tb=short",
                "--color=no",
                "--junitxml=report.xml",
            ],
        )
        assert source.read_bytes() == wanted
        return evidence(name, copy, result)


@pytest.mark.skipif(
    sys.platform != "win32", reason="the Windows filter job builds the bench"
)
@pytest.mark.timeout(480)
def test_windows_plants(capsys: pytest.CaptureFixture[str]) -> None:
    parent = subprocess.check_output(
        ["git", "rev-parse", "HEAD^1"], text=True, timeout=15
    ).strip()
    diff = subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD^1", "HEAD"], text=True, timeout=15
    )
    assert parent == BASE and diff.splitlines() == [HERE.as_posix()], (parent, diff)
    changes = [name for name, (test, _) in PLANTS.items() if test is not None]
    assert len(changes) == 30
    with capsys.disabled():
        print(f"\nProduct head {parent}", flush=True)
        print(check("as it is"), flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(check, name) for name in changes]
            errors: list[Exception] = []
            for name, future in zip(changes, futures, strict=True):
                try:
                    print(future.result(), flush=True)
                except Exception as error:
                    errors.append(error)
                    print(f"{name} | unexpected result", flush=True)
            if errors:
                raise ExceptionGroup("Unexpected Windows results", errors)
        print("All 30 changes failed in the expected scenarios.", flush=True)
