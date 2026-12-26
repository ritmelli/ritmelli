import sys
from pathlib import Path

import pytest

from ritmelli.storage.legacy import folder

pytest_plugins = ("pytester",)


def test_a_path_through_dot_dot_or_inside_a_real_folder_is_real(
    tmp_path: Path,
) -> None:
    assert folder.is_real(tmp_path / "draft" / ".." / "Ritmelli", tmp_path) is True
    assert folder.is_real(tmp_path / "Vitrola" / "x", tmp_path) is True


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows ignores the case")
def test_a_real_folder_in_another_case_is_real(tmp_path: Path) -> None:
    assert folder.is_real(tmp_path / "RITMELLI", tmp_path) is True


def test_a_folder_is_real_when_it_or_its_library_or_logs_resolve_into_a_real_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local, resolve = tmp_path / "local", Path.resolve
    real, draft, other = local / "Ritmelli", tmp_path / "draft", tmp_path / "other"
    junctions = {
        draft / "library": tmp_path / "records",
        real / "library": tmp_path / "music",
        other / "logs": tmp_path / "music",
        local / "Vitrola" / "logs": tmp_path / "records",
        real / "covers" / "library": tmp_path / "elsewhere",
        real / "covers" / "logs": tmp_path / "elsewhere",
    }

    def through_junctions(path: Path) -> Path:
        return junctions.get(path) or resolve(path)

    monkeypatch.setattr(Path, "resolve", through_junctions)
    assert folder.is_real(draft, local) is True
    assert folder.is_real(other, local) is True
    assert folder.is_real(real / "covers", local) is True


def test_the_data_folder_of_a_draft_base_is_not_real(tmp_path: Path) -> None:
    local, draft = tmp_path / "local", tmp_path / "draft"
    assert folder.is_real(folder.found(draft), local) is False


def test_the_base_is_localappdata_or_else_the_home_folder(
    real_data_base: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert folder.base() == tmp_path / "local"
    monkeypatch.delenv("LOCALAPPDATA")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert folder.base() == tmp_path / "home"


def test_a_test_that_reaches_the_base_with_no_fixture_fails(
    pytester: pytest.Pytester, request: pytest.FixtureRequest
) -> None:
    root = request.config.rootpath / "conftest.py"
    pytester.makeconftest(root.read_text(encoding="utf-8"))
    pytester.makepyfile(
        "import pytest\n"
        "from ritmelli.storage.legacy import folder\n"
        "def test_caught():\n"
        "    with pytest.raises(RuntimeError):\n"
        "        folder.base()\n"
    )
    result = pytester.runpytest_inprocess()
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(
        ["*Failed: ritmelli.storage.legacy.folder.base acts on this PC*"]
    )
