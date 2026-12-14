from pathlib import Path

import finding
import pytest
from finding_test import FakeGh, record


def test_a_pattern_under_a_name_review_md_lists_exits_with_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    name = "scenario-passes-without-the-rule"
    with pytest.raises(SystemExit) as stop:
        record(gh, tmp_path, name=name, kind="pattern")
    assert stop.value.code == 2
    listed = f"REVIEW.md lists {name}, and a listed item is a finding of the PR"
    assert f"--kind pattern: {listed}\n" in capsys.readouterr().err
    assert not gh.issue


@pytest.mark.parametrize("kind", ["bug", "leftover", "pattern"])
def test_each_kind_under_a_name_review_md_does_not_list_is_recorded(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = "- `other-name`: a rule.\n  - `long-line`: an example under it.\n"
    (tmp_path / "REVIEW.md").write_text(listed, "utf-8")
    monkeypatch.setattr(finding, "REVIEW", tmp_path / "REVIEW.md")
    gh = FakeGh()
    assert record(gh, tmp_path, kind=kind) == 0


def test_a_rule_under_a_name_review_md_lists_is_recorded(tmp_path: Path) -> None:
    gh = FakeGh()
    assert record(gh, tmp_path, name="scenario-passes-without-the-rule") == 0
