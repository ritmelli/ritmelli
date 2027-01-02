import subprocess
import sys
from pathlib import Path
from typing import Any

import prove
import pytest


@pytest.mark.parametrize(
    ("platform", "given", "command", "script"),
    [
        ("linux", [], "-m ritmelli.app --mock", "a fork of the app"),
        ("linux", ["given"], "given", "given"),
        ("win32", [], "-m ritmelli.app --mock", "-m ritmelli.app --mock"),
    ],
)
def test_only_a_script_of_the_mock_app_on_linux_starts_in_a_fork(
    platform: str,
    given: list[str],
    command: str,
    script: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    started = "not imported"

    def popen(words: list[str], **_: Any) -> None:
        raise OSError(" ".join(words).removeprefix(f"{sys.executable} "))

    def forked(args: list[str]) -> None:
        raise OSError(" ".join([started, *args]))

    def import_once() -> None:
        nonlocal started
        started = "a fork of the app"

    (tmp_path / "mix").mkdir()
    (tmp_path / "mix" / "a.proof.toml").write_text("", "utf-8")
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(prove, "Forked", forked)
    monkeypatch.setattr(prove, "import_once", import_once)
    assert prove.main(["--scripts", str(tmp_path), *given]) == 1
    first, last = sorted(capsys.readouterr().out.splitlines())
    assert first.startswith(f"FAIL a.proof.toml: {script} --seed ")
    assert last == f"FAIL every command: {command}"
