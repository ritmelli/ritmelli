"""A proof file, for a throwaway branch, in filter/bench: raw_voice_open_test.py on the
header as it is and with one place of it changed, each in a copy of its own, and what
stays held after a thousand opens."""

import ctypes
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from bench import RawVoice
from filter_test import NOW
from raw_voice_open_test import ANYONE
from raw_voice_open_test import access as access
from raw_voice_open_test import name as name
from raw_voice_test import FIRST, SECOND

SCENARIOS = "filter/bench/raw_voice_open_test.py"
REFUSED = "test_an_area_that_the_user_made_first_is_refused_and_nothing_is_written_in_it"
READS = "test_only_the_system_and_the_local_service_write_and_the_person_reads"
SERVICES = "test_an_area_that_the_system_or_the_local_service_made_goes_on_with_each_instance"
LOCAL_SERVICE, UNMAPS = "(A;;GA;;;LS)", "            UnmapViewOfFile(area);\n"
IS_SERVICE = "IsWellKnownSid(owner, WinLocalServiceSid)"
FREES, CLOSED = "        Free(now);\n", "        area = nullptr;\n        map = nullptr;\n"
PLANTS = [
    ("nothing", "", "#pragma once", "#pragma once"),
    ("the person writes", READS, "(A;;GR;;;IU)", "(A;;GRGW;;;IU)"),
    ("an administrator writes", READS, LOCAL_SERVICE, LOCAL_SERVICE + "(A;;GA;;;BA)"),
    ("no rule of who made the area", REFUSED, "!found || MadeByAService(map)", "true"),
    ("a refused area keeps its handle", REFUSED, "            Close(0);\n", ""),
    ("only the system", SERVICES, f" || {IS_SERVICE}", ""),
    ("the network service too", SERVICES, IS_SERVICE, f"{IS_SERVICE} || IsWellKnownSid(owner, WinNetworkServiceSid)"),
    ("a close keeps the view", READS, UNMAPS, "            (void)0;\n"),
    ("a close wipes the beat", READS, UNMAPS, f"            area->owner_beat = 0;\n{UNMAPS}"),
    ("a close frees nothing", READS, FREES, "        (void)now;\n"),
    ("a close in the wait does not beat", SERVICES, FREES, "        if (now > waits_until) Free(now);\n"),
    ("a close forgets the wait", SERVICES, CLOSED, f"{CLOSED}        waits_until = INT64_MIN;\n"),
]


def changed(text: str, edits: list[str]) -> str:
    old, new = edits
    assert text.count(old) == 1, old
    return text.replace(old, new)


def tried(folder: Path, edits: list[str]) -> list[str]:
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
        if not (seen if scenario else lines[-1].startswith("3 passed in ")):
            missed.append(plant)
        with capsys.disabled():
            print(f"\n{'MISSED' if plant in missed else 'ok'} | {plant} | {lines[-1]}", end="")
            print(*[f"\n     {line[:200]}" for line in lines[:-1]], end="")
    assert missed == []


@pytest.mark.timeout(60)
def test_a_thousand_opens_of_each_kind_leave_no_handle(
    name: str, access: str, capsys: pytest.CaptureFixture[str]
) -> None:
    kernel = ctypes.WinDLL("kernel32")

    def handles() -> int:
        count = ctypes.c_uint32()
        assert kernel.GetProcessHandleCount(ctypes.c_void_p(-1), ctypes.byref(count))
        return count.value

    kept = RawVoice(FIRST), RawVoice(FIRST)
    assert kept[0].open(f"{name}a", access + ANYONE) and kept[1].open(f"{name}b", access)
    opened = RawVoice(SECOND)
    kinds = (
        ("a new area", name, access, True),
        ("an area of the user", f"{name}a", access + ANYONE, False),
        ("an area with no right to write", f"{name}b", access, False),
        ("an access that is no access", name, "no access", False),
    )
    for kind, at, text, opens in kinds:
        before = handles()
        for _ in range(1000):
            assert (opened.open(at, text) is not None) is opens
            opened.close(NOW)
        with capsys.disabled():
            print(f"\n{kind}: {handles() - before} handles more after 1000", end="")
        assert handles() - before < 10
    for each in kept:
        each.close(NOW)
