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
OCCURRENCES = {
    "#417": (
        """\
pytest_ini.read(os.path.join(SPECPATH, os.pardir, "pytest.ini"), encoding="utf-8")
    hiddenimports=collect_submodules(
        "ritmelli", filter=lambda name: not any(fnmatchcase(f"{name.split('.')[-1]}.py", t) for t in tests)
""",
        ["src/ritmelli/**", "pytest.ini"],
    ),
    "#445": (
        """\
data = collect_data_files("ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml"])
""",
        ["src/ritmelli/**"],
    ),
    "#984": (
        """\
data = collect_data_files(
    "ritmelli", includes=["**/messages.toml", "features/voice/effects/*.toml", "ports/voice_changer/voices.json"]
)
ui = os.path.join(SPECPATH, os.pardir, "ui")
""",
        ["src/ritmelli/**", "ui/**"],
    ),
}
NO_FILTER = """on:
  pull_request:
  push:
    branches: [main]
    paths:
      - docs/**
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


def flagged(workflow: str, spec: Path = rule.SPEC) -> list[tuple[int, str]]:
    with mock.patch.object(rule, "SPEC", spec):
        found = rule.check(Path(rule.FILES), ast.parse(""), workflow)
    return [(line, message.split()[0]) for line, message in found]


def written(tmp_path: Path, spec: str) -> Path:
    path = tmp_path / "ritmelli.spec"
    path.write_text(spec, "utf-8")
    return path


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    spec, missing = OCCURRENCES[pr]
    assert flagged(BEFORE, written(tmp_path, spec)) == [(5, m) for m in missing]


def test_the_build_of_today_and_a_build_with_no_filter_pass() -> None:
    today = (ROOT / rule.FILES).read_text("utf-8")
    assert (flagged(today), flagged(NO_FILTER)) == ([], [])


def test_a_glob_covers_only_what_it_matches(tmp_path: Path) -> None:
    spec = written(tmp_path, PACKED)
    assert flagged(NARROWER, spec) == [
        (4, "src/ritmelli/**"),
        (4, "installer/vendor/downbeat.onnx"),
        (4, "ui/**"),
    ]


def test_a_spec_that_collects_no_ritmelli_package_is_flagged(tmp_path: Path) -> None:
    spec = written(tmp_path, 'data += collect_data_files("ytmusicapi")\n')
    assert flagged(BEFORE, spec) == [(5, "installer/ritmelli.spec")]
