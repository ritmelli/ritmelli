import io
import runpy
import sys
from pathlib import Path

import pr_body
import pytest
from check_test import committed, git

TOOL = Path(__file__).with_name("pr_body.py")
REQUEST = "Type 4: asked by the owner on 30/11: the review rounds in the body."
ROUNDS = (
    "Round 1, three reviewers: two findings, each reproduced and fixed.\n"
    "Round 2 on `1234567`: one reviewer. No findings.\n"
)
REVIEW = (
    f"## Review\n\n{ROUNDS}Round 3 on `1234567`: one reviewer. No findings.\n"
    "No open findings, besides the rule finding of round 1, recorded.\n"
)
TEXT = "Nothing changes for the person using the app.\n"
PROOF = "## Proof\n\nVerdict: PASS on 1234567\n"
COMMENT = '<!-- After "Kind: ", one kind of kinds.toml. -->'
ASKED = (
    'a core PR names who asked for it on the first line after "Kind: core":'
    ' "Type 1: " to "Type 4: ", as "Core" in docs/CONTRIBUTING.md says\n'
)
NO_ROUND = (
    '"## Review" has no "Round {}" line: a PR has 3 review rounds,'
    " as review.toml says\n"
)
OPEN = '"## Review" has no "No open findings." line: write it once no finding is open\n'
NO_REVIEW = 'the PR body has no "## Review" section: the review rounds go under it\n'


def left_before(_base: str, _head: str) -> bool:
    return False


def planted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, rounds: int
) -> tuple[str, str, str]:
    review = tmp_path / "review.toml"
    review.write_text(f"rounds = {rounds}\n", "utf-8")
    monkeypatch.setattr(pr_body, "left_with_the_limits", left_before)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(body.encode())))
    return str(review), "HEAD^", "HEAD"


@pytest.mark.timeout(10)
def test_a_full_core_body_with_windows_line_ends_passes_as_a_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = f"Kind: core\n\n{COMMENT}\n{REQUEST}\n\n{TEXT}\n{PROOF}\n{REVIEW}"
    ends = planted(tmp_path, monkeypatch, body.replace("\n", "\r\n"), 3)
    git(tmp_path, "init", "-q")
    committed(tmp_path, {"tools/pr_body.py": ""})
    committed(tmp_path, {"a.py": "a = 1\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(TOOL), *ends])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (done.value.code, capsys.readouterr().out) == (0, "")


def test_each_broken_rule_prints_its_line_and_a_later_section_does_not_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    notes = "## Notes\n\nRound 3 on `1234567`: one reviewer.\nNo open findings.\n"
    round_12 = "Round 12 on `1234567`: one reviewer.\n"
    body = f"Kind: core\n\nType 4: \n\n## Review\n\n{round_12}{notes}"
    code = pr_body.main(*planted(tmp_path, monkeypatch, body, 3))
    rounds = "".join(NO_ROUND.format(n) for n in (1, 2, 3))
    assert (code, capsys.readouterr().out) == (1, f"{ASKED}{rounds}{OPEN}")


def test_a_request_after_a_paragraph_is_not_the_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = f"Kind: core\n{TEXT}\n{REQUEST}\n\n{REVIEW}"
    code = pr_body.main(*planted(tmp_path, monkeypatch, body, 3))
    assert (code, capsys.readouterr().out) == (1, ASKED)


def test_a_kind_other_than_core_needs_no_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = f"Kind: command\n\n{REVIEW}"
    code = pr_body.main(*planted(tmp_path, monkeypatch, body, 3))
    assert (code, capsys.readouterr().out) == (0, "")


def test_a_body_with_no_review_section_names_the_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = "Kind: core\n"
    code = pr_body.main(*planted(tmp_path, monkeypatch, body, 3))
    assert (code, capsys.readouterr().out) == (1, f"{ASKED}{NO_REVIEW}")


def test_the_rounds_of_review_toml_are_read_under_the_review_heading_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    headings = "The rounds sit under ## Review\n\n## Reviewers\n\n## Review\n\n"
    review = f"{ROUNDS}A `## Proof` line moved.\nNo open findings.\n"
    body = f"Kind: core\n{REQUEST}\n{headings}{review}"
    code = pr_body.main(*planted(tmp_path, monkeypatch, body, 2))
    assert (code, capsys.readouterr().out) == (0, "")
