import build_info
import pytest

COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER = "0" * 40


def test_an_exe_frozen_from_another_commit_exits_naming_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def git(*args: str) -> str:
        return f"{COMMIT}\n" if args == ("rev-parse", "HEAD") else ""

    monkeypatch.setattr(build_info, "git", git)
    described = {
        "version": "1.2.0",
        "commit": COMMIT,
        "modules": build_info.source_modules(),
        "modes": sorted(build_info.MODES),
        "updater": None,
    }
    assert build_info.build_info(described, [])["commit"] == COMMIT
    with pytest.raises(SystemExit) as exited:
        build_info.build_info(described | {"commit": OTHER}, [])
    assert exited.value.code == f"the exe is of the commit {OTHER}, not {COMMIT}"
