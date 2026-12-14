import ast
from pathlib import Path
from unittest import mock

import pytest
import workflow_runs_path_outside_its_filter as rule

ROOT = Path(__file__).resolve().parents[2]
BEFORE = """name: Build

on:
  pull_request:
    paths:
      - installer/**
      - filter/**
      - src/ritmelli/app.py
      - src/ritmelli/machine/**
      - src/ritmelli/update/**
      - src/ritmelli/transports/**
      - pyproject.toml
      - uv.lock
      - .github/workflows/build.yml
      - .github/actions/**
  push:
    branches: [main]
"""
WIDENED = """name: Build

on:
  pull_request:
    paths:
      - installer/**
      - filter/**
      - src/ritmelli/**
      - ui/**
      - pytest.ini
      - pyproject.toml
      - uv.lock
      - .github/workflows/build.yml
      - .github/actions/**
  push:
    branches: [main]
"""
OCCURRENCES = {
    "#417": (
        BEFORE,
        """\
pytest_ini.read(os.path.join(SPECPATH, os.pardir, "pytest.ini"), encoding="utf-8")
    hiddenimports=collect_submodules(
        "ritmelli", filter=lambda name: not any(fnmatchcase(f"{name.split('.')[-1]}.py", t) for t in tests)
""",
        "",
        ["src/ritmelli/**", "pytest.ini", ".python-version"],
    ),
    "#445": (
        BEFORE,
        """\
data = collect_data_files("ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml"])
""",
        "",
        ["src/ritmelli/**", ".python-version"],
    ),
    "#984": (
        BEFORE,
        """\
data = collect_data_files(
    "ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml", "ports/voice_changer/voices.json"]
)
ui = os.path.join(SPECPATH, os.pardir, "ui")
""",
        "",
        ["src/ritmelli/**", "ui/**", ".python-version"],
    ),
    "#1168": (
        WIDENED,
        """\
data = collect_data_files(
    "ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml", "ports/voice_changer/voices.json"]
)
ui = os.path.join(SPECPATH, os.pardir, "ui")
pytest_ini.read(os.path.join(SPECPATH, os.pardir, "pytest.ini"), encoding="utf-8")
""",
        """\
Source: "{#App}\\*"; DestDir: "{app}"; Excludes: "\\bin"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "{#App}\\..\\TERCEIROS.txt"; DestDir: "{app}"; Flags: ignoreversion
""",
        ["LICENSE", ".python-version"],
    ),
}
NO_FILTER = """on:
  pull_request:
  push:
    branches: [main]
"""
NARROWER = """on:
  pull_request:
    branches: [main]
    paths:
      - installer/*
      - src/ritmelli/*
      - "*.ini"
      - 'ui/*'
"""
PACKED = """\
data = collect_data_files("ritmelli", includes=["**/messages.toml"])
    [os.path.join(SPECPATH, os.pardir, "src", "ritmelli", "app.py")],
data += [(os.path.join(SPECPATH, "vendor", "downbeat.onnx"), "models")]
ui = os.path.join(SPECPATH, os.pardir, "ui")
pytest_ini.read(os.path.join(SPECPATH, os.pardir, "pytest.ini"), encoding="utf-8")
"""
SETUP = 'Source: "..\\ui\\index.html"; DestDir: "{app}"\n'
OTHER_PACKAGE = 'data += collect_data_files("ytmusicapi")\n'


def flagged(
    workflow: str, spec: Path = rule.SPEC, iss: Path = rule.ISS
) -> list[tuple[int, str]]:
    with mock.patch.multiple(rule, SPEC=spec, ISS=iss):
        found = rule.check(Path(rule.FILES), ast.parse(""), workflow)
    return [(line, message.split()[0]) for line, message in found]


def written(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, "utf-8")
    return path


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    workflow, spec, iss, missing = OCCURRENCES[pr]
    setup = written(tmp_path, "ritmelli.iss", iss)
    found = flagged(workflow, written(tmp_path, "ritmelli.spec", spec), setup)
    assert found == [(5, m) for m in missing]


def test_the_build_of_today_and_a_build_with_no_filter_pass() -> None:
    today = (ROOT / rule.FILES).read_text("utf-8")
    assert (flagged(today), flagged(NO_FILTER)) == ([], [])


def test_a_narrower_glob_and_a_spec_it_cannot_read_are_flagged(tmp_path: Path) -> None:
    spec = written(tmp_path, "ritmelli.spec", PACKED)
    setup = written(tmp_path, "ritmelli.iss", SETUP)
    unread = written(tmp_path, "unread.spec", OTHER_PACKAGE)
    assert flagged(NARROWER, spec, setup) == [
        (4, "src/ritmelli/**"),
        (4, "installer/vendor/downbeat.onnx"),
        (4, "ui/**"),
        (4, "pyproject.toml"),
        (4, "uv.lock"),
        (4, ".python-version"),
    ]
    assert flagged(BEFORE, unread) == [(5, "installer/ritmelli.spec")]
