"""A proof file, for a throwaway branch, in filter/bench beside core_proof.py:
raw_voice_test.py on the header as it is, and with one place of it changed, each in a
copy of its own."""

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from core_proof import changed

SCENARIOS = "filter/bench/raw_voice_test.py"
WRITTEN = "test_a_reader_gets_each_block_as_written_also_past_the_end_of_the_area"
WAITS = "test_who_takes_the_place_of_a_stopped_owner_only_beats_until_its_wait_ends"
FREED = "test_a_place_that_its_owner_freed_is_written_at_once_and_a_wait_frees_nothing"
LIMIT, SAMPLES = "frames > RAW_VOICE_SAMPLES / 4", "        for (uint32_t i = 0; i < frames; i++) {"
START = "(uint64_t)last.start + last.frames"
PLANTS = [
    ("nothing", "", "#pragma once", "#pragma once"),
    ("a block of half the area", WRITTEN, LIMIT, "frames > RAW_VOICE_SAMPLES / 2"),
    ("a silent block is dropped", WRITTEN, LIMIT, f"{LIMIT} || (voice[0] == 0 && voice[frames * channels - 1] == 0)"),
    ("the start in 32 bits", WRITTEN, START, f"(uint32_t)({START})"),
    ("the place freed in the middle of a block", WRITTEN, SAMPLES, f"        Free(now);\n{SAMPLES}"),
    ("the owner holds 499 ms", WAITS, "now - RAW_VOICE_BEAT_MS", "now - 499"),
    ("the wait counts from the start of the block", WAITS, "(int64_t)clock() +", "now +"),
    ("a block in the wait", WAITS, "if (now <= waits_until)", "if (now == waits_until)"),
    ("the place freed in the wait", FREED, "if (area && now > waits_until)", "if (area && now)"),
    ("the place kept in the wait with no beat", FREED, "            area->owner_beat = now;\n", ""),
]


def tried(folder: Path, edits: tuple[str, ...]) -> list[str]:
    root = Path(__file__).parents[2]
    skip = shutil.ignore_patterns("out", "__pycache__", Path(__file__).name)
    shutil.copytree(root / "filter", folder / "filter", ignore=skip)
    for each in ("pytest.ini", "conftest.py"):
        shutil.copy(root / each, folder)
    header = folder / "filter/raw_voice/raw_voice.h"
    header.write_text(changed(header.read_text("utf-8"), edits), "utf-8")
    build = "powershell -ExecutionPolicy Bypass -File filter/bench/build.ps1".split()
    built = subprocess.run(build, cwd=folder, capture_output=True, text=True)
    assert built.returncode == 0, built.stdout + built.stderr
    run = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", SCENARIOS]
    env = {**os.environ, "COLUMNS": "400"}
    said = subprocess.run(run, cwd=folder, env=env, capture_output=True, text=True)
    lines = said.stdout.splitlines()
    return [line for line in lines if line.startswith(("FAILED", "ERROR"))] + lines[-1:]


@pytest.mark.timeout(500)
def test_each_change_of_the_header_fails_its_scenario(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with ThreadPoolExecutor(4) as pool:
        turns = [
            pool.submit(tried, tmp_path / str(n), edits)
            for n, (_, _, *edits) in enumerate(PLANTS)
        ]
        said = [turn.result() for turn in turns]
    missed = []
    for (plant, scenario, *_), lines in zip(PLANTS, said, strict=True):
        failed = [line for line in lines if f"::{scenario} - " in line and line.startswith("FAILED")]
        reasons = ("assert ", "AssertionError", "Failed: DID NOT RAISE")
        seen = any(line.split(" - ", 1)[1].startswith(reasons) for line in failed)
        if not (seen if scenario else lines[-1].startswith("4 passed in ")):
            missed.append(plant)
        with capsys.disabled():
            print(f"\n{'MISSED' if plant in missed else 'ok'} | {plant} | {lines[-1]}", end="")
            print(*[f"\n     {line[:200]}" for line in lines[:-1]], end="")
    assert missed == []
