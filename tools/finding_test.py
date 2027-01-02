import json
import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from subprocess import CalledProcessError
from typing import Any, cast

import finding
import pytest

ISSUES = "https://github.com/ritmelli/ritmelli/issues"


def asked(words: Iterator[tuple[str, str]]) -> dict[str, Any]:
    """The fields of one level of a query, each with its arguments and its fields."""
    fields: dict[str, Any] = {}
    name = ""
    for word, arguments in words:
        if word == "}":
            break
        if word == "{":
            fields[name] |= asked(words)
        else:
            name = word
            fields[name] = {"": arguments}
    return fields


def answered(value: Any, part: dict[str, Any]) -> Any:
    """Only the fields that part of a query asks for, and its page of each list. A value
    with a type under "on" has to be asked in that type, as GitHub requires."""
    if isinstance(value, dict):
        whole = cast(dict[str, Any], value)
        part = part[whole["on"]] if "on" in whole else part
        return {key: answered(whole[key], part[key]) for key in whole if key in part}
    if not isinstance(value, list):
        return value
    nodes, fields = cast(list[Any], value), part["nodes"]
    [after] = re.findall(r"after: (\w+)", part[""]) or ["0"]
    [(side, size)] = re.findall(r"(first|last): (\d+)", part[""])
    start = int(after) if side == "first" else max(0, len(nodes) - int(size))
    end = start + int(size)
    more = {"hasNextPage": len(nodes) > end, "endCursor": str(end)}
    shown = [answered(n, fields.get("Issue", fields)) for n in nodes[start:end]]
    return answered({"pageInfo": more}, part) | {"nodes": shown}


def node(issue: dict[str, Any]) -> dict[str, Any]:
    pulls = [pr and {"on": "PullRequest", "number": pr} for pr in issue["closers"]]
    return issue | {
        "timelineItems": [{"on": "ClosedEvent", "closer": pull} for pull in pulls],
        "state": issue["state"].upper(),
        "stateReason": issue["reason"] and issue["reason"].upper(),
        "labels": [{"name": label} for label in issue["labels"]],
    }


def sent(flag: str, field: str) -> tuple[str, str]:
    """The name and the value of a field as gh sends them. Only in a field of -F does it
    fill in the repository and read null, which here is no value."""
    name, value = field.split("=", 1)
    if flag == "-F":
        value = value.replace("{owner}", "an-owner").replace("{repo}", "a-repo")
        value = "" if value == "null" else value
    return name, value


class FakeGh:
    def __init__(self) -> None:
        self.issue: dict[str, Any] = {}
        self.issues: list[dict[str, Any]] = []
        self.unsearched: set[int] = set()
        self.pulls: dict[str, str | None] = {}
        self.permission: str | None = "WRITE"
        self.refuses_writes = False
        self.renamed = False
        self.calls: list[str] = []

    def graphql(self, query: str, **variables: str) -> dict[str, Any]:
        """The search still gives an issue whose label left, as GitHub does for a while,
        and not yet the ones in unsearched. A number that is not in pulls is no PR: its
        address gives null. GitHub refuses a variable no field uses, and a field of an
        address with no type."""
        for name, value in variables.items():
            assert query.count(f"${name}") > 1
            query = query.replace(f"${name}", value)
        assert "itemTypes: [CLOSED_EVENT]" in query
        words = re.findall(r"(\w+|[{}])(\([^)]*\))?", query)
        fields = asked(iter(words))["query"]
        where, page = fields["repository"][""], fields["repository"]["issues"][""]
        assert where.startswith("(owner: an-owner, name: a-repo")
        if self.renamed and "followRenames: false" in where:
            raise CalledProcessError(1, "gh")
        newest = [node(issue) for issue in reversed(self.issues)]
        listed = newest[:: 1 if "field: CREATED_AT, direction: DESC" in page else -1]
        if 'labels: ["finding"]' in page:
            listed = [i for i in listed if {"name": "finding"} in i["labels"]]
        repository = {"viewerPermission": self.permission, "issues": listed}
        if "search" not in fields:
            return answered({"repository": repository}, fields)
        terms, title, _ = variables["search"].split('"')
        assert terms == "repo:an-owner/a-repo is:issue label:finding in:title "
        assert "type: ISSUE" in fields["search"][""]
        seen = [i for i in newest if i["number"] not in self.unsearched]
        hits = [i for i in seen if i["title"].startswith(title)]
        address, number = fields["resource"][""].rsplit("/", 1)
        assert address == "(url: https://github.com/an-owner/a-repo/pull"
        assert "PullRequest" in fields["resource"]
        number = number.rstrip(")")
        pull = None
        if number in self.pulls:
            pull = {"on": "PullRequest", "mergedAt": self.pulls[number]}
        found = {"repository": repository, "search": hits, "resource": pull}
        return answered(found, fields)

    def __call__(self, *args: str) -> str:
        self.calls.append(" ".join(args[:2]))
        verb, issues = args[:2], self.issues
        issue = issues[int(args[2]) - 1] if args[2].isdigit() else {}
        arg = dict(pairwise(args[2:]))
        if verb == ("api", "graphql"):
            variables = dict(map(sent, args[2::2], args[3::2]))
            return json.dumps({"data": self.graphql(**variables)})
        if verb == ("issue", "view"):
            return json.dumps({key: issue[key] for key in arg["--json"].split(",")})
        if self.refuses_writes:
            raise CalledProcessError(1, "gh")
        if verb == ("issue", "create"):
            number = len(issues) + 1
            self.issue = {
                "number": number,
                "state": "open",
                "reason": None,
                "closedAt": None,
                "closers": [],
                "comments": [],
            }
            self.issue |= {"title": arg["--title"], "body": arg["--body"]}
            self.issue["labels"] = [arg["--label"]]
            self.issue["url"] = f"{ISSUES}/{number}"
            issues.append(self.issue)
        elif verb == ("issue", "comment"):
            issue["comments"].append({"body": arg["--body"]})
        elif verb == ("issue", "reopen"):
            issue["state"] = "open"
        elif verb == ("issue", "edit") and "--add-label" in arg:
            issue["labels"].append(arg["--add-label"])
        elif verb == ("issue", "edit"):
            issue["labels"].remove(arg["--remove-label"])
        elif verb == ("issue", "close"):
            issue["state"] = "closed"
        return ""


def record(gh: FakeGh, tmp_path: Path, *flags: str, **fields: str | None) -> int:
    output = tmp_path / "ruff.txt"
    output.write_text("src/a.py:3:89: E501 Line too long (91 > 88)\n", "utf-16")
    given = {
        "name": "long-line",
        "kind": "rule",
        "pr": "7",
        "file": "src/a.py",
        "line": "3",
        "command": "uv run ruff check --select E501",
        **fields,
    }
    argv = [part for key, v in given.items() if v for part in (f"--{key}", v)]
    return finding.main(["record", *argv, *flags, "--output-file", str(output)], gh)


def test_a_new_name_creates_the_issue(tmp_path: Path) -> None:
    gh = FakeGh()
    assert record(gh, tmp_path) == 0
    assert gh.issue["title"] == "finding: long-line"
    assert "<!-- occurrence pr=7 file=src/a.py line=3 kind=rule -->" in gh.issue["body"]
    assert "E501 Line too long" in gh.issue["body"]


def test_the_same_name_in_another_pr_comments_and_promotes(tmp_path: Path) -> None:
    gh = FakeGh()
    record(gh, tmp_path)
    record(gh, tmp_path, pr="8")
    assert "pr=8 " in gh.issue["comments"][0]["body"]
    assert gh.issue["labels"] == ["finding", "promote"]


def test_the_same_pr_twice_counts_once(tmp_path: Path) -> None:
    gh = FakeGh()
    record(gh, tmp_path)
    record(gh, tmp_path)
    assert len(gh.issue["comments"]) == 1
    assert gh.issue["labels"] == ["finding"]


def test_a_closed_issue_reopens_with_rule_missed(tmp_path: Path) -> None:
    gh = FakeGh()
    record(gh, tmp_path)
    record(gh, tmp_path, pr="8")
    gh.issue |= {"state": "closed", "reason": "completed"}
    record(gh, tmp_path, pr="9")
    assert gh.issue["state"] == "open"
    assert "pr=9 " in gh.issue["comments"][1]["body"]
    assert gh.issue["labels"] == ["finding", "promote", "rule-missed"]


def test_twin_issues_count_as_one_and_fold_into_the_lowest_number(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    record(gh, tmp_path)
    record(gh, tmp_path, name="long-lines", pr="8")
    gh.issue["title"] = "finding: long-line"
    capsys.readouterr()
    finding.main(["list"], gh)
    assert capsys.readouterr().out == f"long-line  2 PRs  {ISSUES}/1\n"
    record(gh, tmp_path, pr="7")
    record(gh, tmp_path, pr="7")
    first, twin = gh.issues
    bodies = [comment["body"] for comment in first["comments"]]
    assert "pr=7 " in bodies[0] and twin["body"].endswith(bodies[1])
    assert first["labels"] == ["finding", "promote"]
    assert twin["state"] == "closed" and twin["labels"] == []
    assert twin["comments"] == [{"body": "Duplicate of #1"}]


def test_a_missing_field_or_a_bad_name_exits_with_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    gh = FakeGh()
    bad = {
        "required: --kind": {"kind": None},
        "required: --line": {"line": None},
        "--name: 'Long_": {"name": "Long_Line"},
    }
    for error, fields in bad.items():
        with pytest.raises(SystemExit) as stop:
            record(gh, tmp_path, **fields)
        assert stop.value.code == 2
        assert error in capsys.readouterr().err
    assert not gh.issue
