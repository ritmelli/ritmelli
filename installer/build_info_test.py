import json
import subprocess
from pathlib import Path
from typing import Any

import build_info
import pytest

from ritmelli.machine.dll_identity_test import PDB, dll

KEY = "volume.needs_level_or_step"
TEXT = {"en": "Say a level."}
SOURCE = {"commands": {"volume": {"roles": ["pc"]}}, "messages": {KEY: TEXT}}
DIST = {
    "setup.exe": b"",
    "ritmelli/ritmelli.exe": b"",
    "ritmelli/_internal/_ssl.pyd": b"",
    "ritmelli/_internal/modules.txt": b"_ssl.pyd\nmicfx.dll\nritmelli.exe\nvoz.dll",
    "ritmelli/_internal/microfone/micfx.dll": dll(PDB),
    "ritmelli/_internal/microfone/voz.dll": dll(PDB, stamp=7),
}


@pytest.fixture
def described(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    def git(*_: str) -> str:
        return ""

    monkeypatch.setattr(build_info, "git", git)
    rest = {"modes": sorted(build_info.MODES), "updater": None, "version": "0.900.12"}
    return {"modules": build_info.source_modules(), **rest}


def frozen(dist: Path, **changed: bytes) -> list[Path]:
    """The artifacts of a dist with the files of DIST, some changed or added."""
    for name, data in (DIST | changed).items():
        (dist / name).parent.mkdir(parents=True, exist_ok=True)
        (dist / name).write_bytes(data)
    return [dist / "ritmelli" / "ritmelli.exe", dist / "setup.exe"]


def compare(tmp_path: Path, exe: dict[str, Any], source: dict[str, Any]) -> None:
    files = [tmp_path / "exe.json", tmp_path / "source.json"]
    for file, built in zip(files, [exe, source], strict=True):
        file.write_text(json.dumps(built), encoding="utf-8")
    build_info.main(["contract", *map(str, files)])


def test_two_equal_contracts_pass(tmp_path: Path) -> None:
    compare(tmp_path, SOURCE, SOURCE)


@pytest.mark.parametrize(
    ("exe", "source", "named"),
    [
        (
            {**SOURCE, "messages": {}},
            SOURCE,
            f"the exe's contract lacks messages.{KEY}",
        ),
        (
            SOURCE,
            {**SOURCE, "commands": {}},
            "the source's contract lacks commands.volume",
        ),
        (
            {**SOURCE, "messages": {KEY: {**TEXT, "en": ""}}},
            SOURCE,
            f'messages.{KEY}.en differs: "" in the exe, "Say a level." in the source',
        ),
    ],
)
def test_a_contract_with_one_change_exits_naming_it(
    tmp_path: Path, exe: dict[str, Any], source: dict[str, Any], named: str
) -> None:
    with pytest.raises(SystemExit) as exited:
        compare(tmp_path, exe, source)
    assert exited.value.code == named


def test_the_exe_leaves_out_the_tests_of_pytest_ini_and_0_900_builds_are_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, described: dict[str, Any]
) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\npython_files = app_*.py\n", "utf-8")
    monkeypatch.setattr(build_info, "ROOT", tmp_path)
    modules = build_info.source_modules()
    named = ("ritmelli.app_test", "ritmelli.audio.mock_test")
    assert [m for m in named if m in modules] == ["ritmelli.audio.mock_test"]
    built = build_info.build_info(described | {"modules": modules}, frozen(tmp_path))
    assert built["channel"] == "test"


def test_git_runs_in_the_root_with_a_time_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[list[str], dict[str, object]]] = []

    def run(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        asked.append((command, options))
        return subprocess.CompletedProcess(command, 0, "abc\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert build_info.git("rev-parse", "HEAD") == "abc\n"
    flags = {"capture_output": True, "text": True, "check": True, "timeout": 60.0}
    assert asked == [(["git", "rev-parse", "HEAD"], {"cwd": build_info.ROOT, **flags})]
