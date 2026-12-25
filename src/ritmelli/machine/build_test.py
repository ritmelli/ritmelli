import sys
from pathlib import Path

import pytest

from ritmelli.machine.build import Build, Channel, build

COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.parametrize(
    ("version", "channel"), [("0.900.3", "test"), ("1.2.0", "production")]
)
def test_the_exe_says_the_version_and_the_commit_its_recipe_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, channel: Channel
) -> None:
    shipped = tmp_path / "_internal"
    shipped.mkdir()
    (shipped / "version.txt").write_text(version, "ascii")
    (shipped / "commit.txt").write_text(COMMIT, "ascii")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    assert build() == Build(version, COMMIT, channel)


def test_the_source_is_no_build() -> None:
    assert build() is None
