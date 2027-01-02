import io
import re
import sys
from pathlib import Path

import pr_body
import pytest
from check_test import committed, git

ROOT = Path(__file__).parents[1]
TEMPLATE = ROOT / ".github" / "pull_request_template.md"
GUIDE = ROOT / "docs" / "CONTRIBUTING.md"
SEE = ', see "Its body" in docs/CONTRIBUTING.md'
LONGEST = "x" * 240
TOP = "Kind: core\nType 4: asked by the owner on 30/11: shorter bodies.\n\n"
REVIEW = "## Review\n\nRound 1 on `1234567`: one reviewer.\nNo open findings.\n"


def test_a_body_at_each_limit_passes() -> None:
    six = f"{LONGEST}\n\n" * 6
    links = "Closes #1\nRefs #2, #3 and #4.\n\n"
    cut = f"## What was cut\n\n{LONGEST}x\n\n"
    limits = f"## Known limits\n\n<!-- Only when there is one. -->\n{six}"
    proof = "## Proof\n\n" + f"{LONGEST}x\n" * 7
    body = TOP + six + links + cut + limits + proof + REVIEW
    assert pr_body.past_the_limits(body) == []


def test_each_limit_passed_names_its_line_and_the_guide() -> None:
    links = "Refs #2, which stays open for the rest.\n"
    limits = f"## Known limits\n{LONGEST}x\n" + "A limit.\n" * 6
    body = TOP + "A change.\n" * 6 + links + limits + "## Notes\n" + REVIEW
    assert pr_body.past_the_limits(body) == [
        f"line 12: 241 characters in ## Known limits, the limit is 240{SEE}",
        f'line 19: "## Notes" is no section of the body{SEE}',
        f"the summary has 7 lines, the limit is 6{SEE}",
        f"## Known limits has 7 lines, the limit is 6{SEE}",
    ]


@pytest.mark.timeout(10)
def test_only_a_branch_that_left_with_the_limits_is_held_to_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    committed(tmp_path, {"tools/pr_body.py": "", "review.toml": "rounds = 1\n"})
    git(tmp_path, "switch", "-qc", "older")
    committed(tmp_path, {"a.py": "a = 1\n"})
    git(tmp_path, "switch", "-q", "main")
    committed(tmp_path, {"tools/pr_body.py": Path(pr_body.__file__).read_text("utf-8")})
    git(tmp_path, "switch", "-qc", "newer")
    committed(tmp_path, {"b.py": "b = 1\n"})
    git(tmp_path, "switch", "-q", "older")
    git(tmp_path, "merge", "-q", "--no-edit", "main")
    committed(tmp_path, {"a.py": "a = 2\n"})
    monkeypatch.chdir(tmp_path)
    shown: dict[str, tuple[int, str]] = {}
    for head in ("older", "newer"):
        body = io.BytesIO(f"{TOP}{LONGEST}x\n{REVIEW}".encode())
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(body))
        code = pr_body.main("review.toml", "main", head)
        shown[head] = (code, capsys.readouterr().out)
    long = f"line 4: 241 characters in the summary, the limit is 240{SEE}\n"
    assert shown == {"older": (0, ""), "newer": (1, long)}


def test_the_template_and_the_guide_hold_the_sections_and_the_limits() -> None:
    headings = re.findall("^## .+$", TEMPLATE.read_text("utf-8"), re.MULTILINE)
    guide = GUIDE.read_text("utf-8").split("### Its body\n")[1].split("\n### ")[0]
    listed = re.findall(r"^\d\. `(## .+?)`", guide, re.MULTILINE)
    assert headings == listed == list(pr_body.SECTIONS)
    limits = re.findall(r"up to (\d+)\s+lines of up to (\d+) characters", guide)
    assert limits == [(str(pr_body.LINES), str(pr_body.CHARACTERS))] * 2
