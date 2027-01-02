import io
import re
import sys
from pathlib import Path

import pr_body
import pytest
from check_test import committed, git
from pr_body_path_test import GUIDE, REVIEW

TEMPLATE = GUIDE.parents[1] / ".github" / "pull_request_template.md"
SEE = ', see "Its body" in docs/CONTRIBUTING.md'
LINES = pr_body.LINES
CHARACTERS = pr_body.CHARACTERS
LONGEST = "x" * CHARACTERS
LONG = f"{CHARACTERS + 1} characters in {{}}, the limit is {CHARACTERS}{SEE}"
MANY = f"{{}} has {LINES + 1} lines, the limit is {LINES}{SEE}"
TOP = "Kind: core\nType 4: asked by the owner on 30/11: shorter bodies.\n\n"


def test_a_body_at_each_limit_passes() -> None:
    full = f"{LONGEST}\n  \n" * LINES
    links = "Closes #1\nRefs #2, refs #3: both stay open for the rest.\n\n"
    cut = f"## What was cut\n\n{LONGEST}x\n\n"
    limits = f"## Known limits\n\n<!-- Only when there is one. -->\n{full}"
    proof = "## Proof\n\n" + f"{LONGEST}x\n" * (LINES + 1)
    body = TOP + full + links + cut + limits + proof + REVIEW
    assert pr_body.past_the_limits(body) == []


def test_each_limit_passed_names_its_line_and_the_guide() -> None:
    summary = "A change.\n" * (LINES + 1)
    cut = "## What was cut\n```diff\n## a.py 5 | 4\n```\n"
    limits = f"## Known limits\n{LONGEST}x\n" + "A limit.\n" * LINES
    body = f"{TOP}{summary}{cut}{limits}## Notes\n{REVIEW}"
    found = pr_body.past_the_limits(body)
    long, notes = LINES + 10, 2 * LINES + 11
    assert found == [
        f"line {long}: {LONG.format('## Known limits')}",
        f"line {notes}: a section that the body does not have{SEE}",
        MANY.format("the summary"),
        MANY.format("## Known limits"),
    ]


@pytest.mark.timeout(10)
def test_only_a_branch_that_left_with_the_limits_is_held_to_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    rule = {"tools/pr_body.py": Path(pr_body.__file__).read_text("utf-8")}
    git(tmp_path, "init", "-q", "-b", "main")
    committed(tmp_path, {"tools/pr_body.py": "", "review.toml": "rounds = 1\n"})
    git(tmp_path, "switch", "-qc", "older")
    committed(tmp_path, rule | {"a.py": "a = 1\n"})
    git(tmp_path, "switch", "-q", "main")
    committed(tmp_path, rule)
    git(tmp_path, "switch", "-qc", "newer")
    committed(tmp_path, {"b.py": "b = 1\n"})
    git(tmp_path, "merge", "-q", "--no-edit", "older")
    git(tmp_path, "switch", "-q", "older")
    git(tmp_path, "merge", "-q", "--no-edit", "main")
    monkeypatch.chdir(tmp_path)
    still_open = REVIEW.replace("No open findings.\n", "")
    shown: dict[str, tuple[int, str]] = {}
    for head in ("older", "newer"):
        body = io.BytesIO(f"{TOP}{LONGEST}x\n{still_open}".encode())
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(body))
        code = pr_body.main("review.toml", "main", head)
        shown[head] = (code, capsys.readouterr().out)
    before = f"{pr_body.OPEN}\n"
    long = f"line 4: {LONG.format('the summary')}\n"
    assert shown == {"older": (1, before), "newer": (1, before + long)}


def test_the_template_and_the_guide_hold_the_sections_and_the_limits() -> None:
    headings = re.findall("^## .+$", TEMPLATE.read_text("utf-8"), re.MULTILINE)
    guide = GUIDE.read_text("utf-8").split("### Its body\n")[1].split("\n### ")[0]
    listed = re.findall(r"^\d\. `(## .+?)`", guide, re.MULTILINE)
    assert headings == listed == list(pr_body.SECTIONS)
    limits = re.findall(r"up to (\d+) lines of up to (\d+) characters", guide)
    assert limits == [(str(LINES), str(CHARACTERS))]
