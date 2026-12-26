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
    covers = local / "Ritmelli" / "covers"
    crossed = {"library": "logs", "logs": "library"}
    pairs = [(name, part) for name in ("Ritmelli", "Vitrola") for part in crossed]
    junctions = {covers / part: tmp_path / "elsewhere" for part in crossed}
    for name, part in pairs:
        away = tmp_path / "away" / name / part
        junctions[local / name / part] = away
        junctions[tmp_path / name / part / crossed[part]] = away

    def through_junctions(path: Path) -> Path:
        return junctions.get(path) or resolve(path)

    monkeypatch.setattr(Path, "resolve", through_junctions)
    drafts = [tmp_path / name / part for name, part in pairs]
    assert [folder.is_real(each, local) for each in (*drafts, covers)] == [True] * 5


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
