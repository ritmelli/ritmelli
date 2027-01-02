import runpy
import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).with_name("mutate.py")
ROOT = TOOL.parents[2]
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
LINUX = ("tools/proof/forked.py", "tools/proof/forked_app.py")
WHY = "left out on Windows, only Linux runs it: a step of the Check changes it"
LEFT_OUT = [f"{path}: {WHY}" for path in LINUX]
OTHER_SURVIVES = "other.py:1: <module>: X = [] -> pass"
SURVIVE = [f"{path}:1: <module>: X = [] -> pass" for path in LINUX]


@pytest.mark.timeout(10)
@pytest.mark.parametrize(
    ("platform", "flags", "said"),
    [
        ("linux", [], [OTHER_SURVIVES, *SURVIVE]),
        ("linux", ["--linux-only"], SURVIVE),
        ("win32", [], [OTHER_SURVIVES, *LEFT_OUT]),
    ],
)
def test_a_file_only_linux_runs_is_changed_there_alone_or_not_and_never_on_windows(
    platform: str,
    flags: list[str],
    said: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ("pytest.ini", "kinds.toml"):
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    for name in ("other.py", *LINUX):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("X = []\n", "utf-8")
    for git in (["git", "init", "-q"], ["git", "add", "-A"]):
        subprocess.run(git, cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "argv", [str(TOOL), EMPTY_TREE, *flags])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (capsys.readouterr().out.splitlines(), done.value.code) == (said, 1)
