import json
import runpy
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import finding
import pytest
from check_test import git, planted

TOOL = Path(__file__).with_name("elevator.py")
RUN = "python tools/lint/run.py"
TYPE = "reportCallIssue"
MARK = "<!-- occurrence pr={} file=a.py line=1 kind=bug{} -->\nFound here.\n"
LISTED = [{"body": "A note."}] * 100
NO_RULE_YET = [
    {"body": MARK.format(9, " found=proof")},
    {"body": MARK.format(3, " found=round-5")},
    {"body": MARK.format(3, " found=round-4")},
    {"body": MARK.format(3, " found=round-5")},
    {"body": "Quoted: " + MARK.format(3, "")},
]
ISSUES: list[dict[str, object]] = [
    {"number": 7, "title": "finding: planted-call", "body": "", "comments": LISTED},
    {
        "title": "finding: quiet-rule",
        "body": MARK.format(2, " found=final-review"),
        "comments": [],
    },
    {
        "title": "finding: no-rule-yet",
        "body": MARK.format(4, ""),
        "comments": NO_RULE_YET,
    },
]
ANSWERS = {
    "issue list --label finding --state all --limit 9999 --json number,title,body,comments": ISSUES,
    "issue view 7 --json comments": {
        "comments": [*LISTED, {"body": MARK.format(5, " found=round-2")}]
    },
}
MAIN = "remotes/origin/main"
PRINTED = """Elevator
rule          born        PRs since  caught writing  escaped to review  last caught
new-rule      -           0          0               {}                  -
planted-call  2026-11-04  2          2 in 2 PRs      {}                  2026-11-08
quiet-rule    2026-11-01  4          0               {}                  -
E1            2026-11-06  1          0               -                  -

Base
tool        rule             caught writing  last caught
pyright     reportCallIssue  1 in 1 PR       2026-11-03
ruff check  F401             1 in 1 PR       2026-11-06

Found in
found in      findings  PRs
writing       7         3
{}
PRs merged since review.toml: 1.
elevator/caught/ holds what each writer's run of the Check noted, not a proof run again.
PRs merged after tools/check.py without their file in elevator/caught/: 2
"""
FOUND_IN = """round-1       0         0
round-2       1         1
round-3       0         0
round-4       1         1
round-5       2         1
proof         0         0
final-review  1         1
unknown       1         1
"""
FOUND_IN_OFFLINE = """round-1       -         -
round-2       -         -
round-3       -         -
proof         -         -
final-review  -         -
unknown       -         -
"""


def kept(key: str, *rows: tuple[str, str, str]) -> list[dict[str, str]]:
    return [{"tool": tool, "rule": rule, key: when} for tool, rule, when in rows]


WITH_FILE = kept(
    "time",
    (RUN, "planted-call", "2026-11-06"),
    ("ruff check", "E1", "2026-11-06"),
    ("ruff check", "F401", "2026-11-06"),
    ("pytest", "uv run pytest", "2026-11-06"),
)
NOT_MERGED = kept(
    "time", (RUN, "planted-call", "2026-11-08T10"), (RUN, "new-rule", "2026-11-08T10")
)
COMMITS = [
    (MAIN, "", "Start", {"tools/lint/quiet_rule.py": ""}),
    ("heads/side", "from :1\n", "Add the check", {"tools/check.py": ""}),
    (MAIN, "merge :2\n", "Merge pull request #2 from x/side", {"tools/check.py": ""}),
    (MAIN, "", "chore(lint): a rule (#3)", {"tools/lint/planted_call.py": ""}),
    (MAIN, "", 'Revert "Merge pull request #2 from x/side"', {"README.md": ""}),
    (
        MAIN,
        "",
        "feat: with its file (#4)",
        {
            "elevator/caught/x.json": json.dumps({"caught": WITH_FILE}),
            "tools/lint/ruff/E1/pr1.py": "",
            "review.toml": "rounds = 3",
        },
    ),
    (MAIN, "", "feat: without its file (#5)", {"tools/lint/planted_call.py": "x"}),
    (MAIN, "", 'Revert "feat: without its file (#5)"', {"README.md": "x"}),
]
UNMERGED = {
    "elevator/caught/history-2026-11.json": json.dumps(
        {"prs": {"3": kept("first", ("pyright", TYPE, "2026-11-03"))}}
    ),
    "elevator/caught/y.json": json.dumps({"caught": NOT_MERGED}),
    "tools/lint/new_rule.py": "",
    "tools/lint/ruff/README.md": "",
}


def plant(root: Path) -> Path:
    stream = ""
    for day, (ref, parent, subject, files) in enumerate(COMMITS, 1):
        when = int(datetime(2026, 11, day, 12, tzinfo=UTC).timestamp())
        stream += f"commit refs/{ref}\nmark :{day}\ncommitter c <c> {when} +0000\n"
        stream += f"data {len(subject)}\n{subject}\n{parent}"
        stream += "".join(
            f"M 644 inline {p}\ndata {len(t)}\n{t}\n" for p, t in files.items()
        )
    git(root, "init", "-q")
    subprocess.run(
        ["git", "fast-import", "--quiet"], cwd=root, input=stream.encode(), check=True
    )
    planted(root, {p: t for *_, files in COMMITS for p, t in files.items()} | UNMERGED)
    return root


def answered(*args: str) -> str:
    return json.dumps(ANSWERS[" ".join(args)])


@pytest.mark.timeout(10)
def test_each_rule_counts_from_its_birth_with_the_history_and_the_issues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(finding, "run_gh", answered)
    main = runpy.run_path(str(TOOL))["main"]
    shown = (main(plant(tmp_path), False), capsys.readouterr().out)
    assert shown == (0, PRINTED.format("0", "1", "1", FOUND_IN))


@pytest.mark.timeout(10)
def test_offline_calls_no_gh_and_shows_a_dash_for_what_escaped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(plant(tmp_path))
    monkeypatch.setattr(finding, "run_gh", None)
    monkeypatch.setattr(sys, "argv", [str(TOOL), "--offline"])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    shown = (done.value.code, capsys.readouterr().out)
    assert shown == (0, PRINTED.format("-", "-", "-", FOUND_IN_OFFLINE))
