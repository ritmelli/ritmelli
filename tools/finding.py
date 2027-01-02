"""Record a review finding as a GitHub issue.

A second PR adds the label promote, unless the issue stays closed.
"""

import argparse
import ctypes
import getpass
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

EXAMPLE = """examples:
  uv run python tools/finding.py list
  uv run python tools/finding.py record --name redundant-process-flag --kind leftover \\
    --pr 123 --file src/ritmelli/ports/process/run.py --line 40 \\
    --command "uv run ruff check" --output-file ruff.txt --found-in round-2 --dry-run
"""
INTRO = "Recorded by `tools/finding.py`. See Findings in the contributor guide.\n\n"
LABELS = {
    "finding": ("d93f0b", "A problem a review found"),
    "promote": ("0e8a16", "In two PRs: waits for the owner's triage"),
    "rule-missed": ("b60205", "Its lint rule let it through"),
}
FIELDS = "number title url state stateReason closedAt labels(first: 100) {nodes {name}}"
TEXTS = """body comments(first: 100) {pageInfo {hasNextPage} nodes {body}}
    timelineItems(last: 1, itemTypes: [CLOSED_EVENT]) {
      nodes {... on ClosedEvent {closer {... on PullRequest {number}}}}
    }"""
PAGE = 'labels: ["finding"], first: 100, orderBy: {field: CREATED_AT, direction: DESC}'
FIND = f"""query($owner: String!, $repo: String!, $search: String!, $pull: URI!) {{
  search(query: $search, type: ISSUE, first: 100) {{
    pageInfo {{hasNextPage}} nodes {{... on Issue {{{FIELDS} {TEXTS}}}}}
  }}
  repository(owner: $owner, name: $repo, followRenames: false) {{
    viewerPermission issues({PAGE}) {{nodes {{{FIELDS}}}}}
  }}
  resource(url: $pull) {{... on PullRequest {{mergedAt}}}}
}}"""
LIST = f"""query($owner: String!, $repo: String!, $after: String) {{
  repository(owner: $owner, name: $repo) {{issues({PAGE}, after: $after) {{
    pageInfo {{hasNextPage endCursor}} nodes {{{FIELDS} {TEXTS}}}
  }}}}
}}"""
WRITERS = {"ADMIN", "MAINTAIN", "WRITE"}
NAME = "[a-z][a-z0-9-]{2,60}"
CYCLE = "round-[1-9][0-9]*|proof|final-review"
OCCURRENCE = re.compile(
    r"^<!-- occurrence pr=(\d+) (?:.* found=([\w-]+) -->)?", re.MULTILINE
)
LIMIT = 4000
GH_TIMEOUT = 60.0
ROOT = Path(__file__).parents[1]
REVIEW = ROOT / "REVIEW.md"
ITEM = re.compile(rf"^- `({NAME})`:", re.MULTILINE)
CHANGE_OF_FOLDER = re.compile(r"""cd +(?:"([^"]+)"|'([^']+)'|(\S+)) *(?:&&|;) *""")
SEPARATORS = r"[\\/]+"
END_OF_NAME = r"(?:(?<=[\\/])|(?![\w-]|\.\w))"
DRIVE = re.compile("([a-z]):", re.IGNORECASE)

Step = tuple[str, list[str]]


@dataclass(frozen=True)
class Issue:
    number: str
    title: str
    url: str
    open: bool
    archived: bool
    closed: str
    closer: frozenset[int]
    labels: frozenset[str]
    prs: frozenset[int]
    occurrences: tuple[str, ...]


def valid_name(text: str) -> str:
    if not re.fullmatch(NAME, text):
        raise argparse.ArgumentTypeError(f"{text!r} does not match ^{NAME}$")
    return text


def valid_found_in(text: str) -> str:
    if not re.fullmatch(CYCLE, text):
        raise argparse.ArgumentTypeError(f"{text!r} does not match ^({CYCLE})$")
    return text


def read_output(path: str) -> str:
    try:
        data = Path(path).read_bytes()
        text = data.decode("utf-16" if data[:2] == b"\xff\xfe" else "utf-8", "replace")
    except OSError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    if not text.strip():
        raise argparse.ArgumentTypeError(f"{path} is empty")
    return text


def short(folder: str) -> str:
    """The 8.3 form Windows gives the folder, which some tools print. The buffer starts
    as the folder, with no room to spare: where the 8.3 form is longer, as for a short
    name with a space, Windows writes nothing in it and the folder stays."""
    buffer = ctypes.create_unicode_buffer(folder)
    kernel = ctypes.WinDLL("kernel32")
    shorten = ctypes.WINFUNCTYPE(
        ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32
    )(("GetShortPathNameW", kernel))
    shorten(folder, buffer, len(buffer))
    return buffer.value


def machine_folders() -> dict[str, str]:
    """The folders of this machine, each with the text a note shows in its place. The
    clone shows as nothing before a separator, so a path inside it reads from the root
    of the clone, and as . alone. The folder pytest names after the user comes by that
    name alone, as pytest resolves the links of the temp folder before it. On Windows,
    each folder also comes in its 8.3 form."""
    folders = {
        f"{ROOT}/": "",
        str(ROOT): ".",
        tempfile.gettempdir(): "<tmp>",
        str(Path.home()): "~",
        f"pytest-of-{getpass.getuser()}": "pytest",
    }
    if sys.platform == "win32":
        folders |= {short(folder): shown for folder, shown in folders.items()}
    return folders


def with_stand_ins(text: str, folders: dict[str, str]) -> str:
    """Each folder, the longest first, shows as its text, with either separator, a
    doubled one too, in any case, and with a drive such as C: written /c too, as Git
    Bash prints it. A folder with no separator at the end matches only where its last
    name ends: in a/clone-old, the folder a/clone does not, and a shorter one shows."""
    for folder in sorted(folders, key=len, reverse=True):
        found = SEPARATORS.join(map(re.escape, re.split(SEPARATORS, folder)))
        found = DRIVE.sub(r"(?:\1:|/\1)", found) + END_OF_NAME
        text = re.sub(found, folders[folder], text, flags=re.IGNORECASE)
    return text


def cleaned(command: str, output: str) -> str:
    """The command and its output as a note shows them, with the folders of
    machine_folders as their text. A cd at the start of the command into the root of
    the clone, its folder bare or in quotes, with or without a separator at the end,
    goes with its && or ;, since the command runs again from there; a cd into another
    folder stays. The output is cut to LIMIT only after that, so the cut leaves no part
    of a folder."""
    folders = machine_folders()
    if move := CHANGE_OF_FOLDER.match(command):
        into = "".join(move.groups("")).rstrip("\\/")
        if with_stand_ins(into, folders) == ".":
            command = command[move.end() :]
    shown = with_stand_ins(output, folders)[:LIMIT].rstrip()
    return f"$ {with_stand_ins(command, folders)}\n{shown}"


def parse(argv: list[str]) -> argparse.Namespace:
    text: dict[str, Any] = {
        "epilog": EXAMPLE,
        "formatter_class": argparse.RawDescriptionHelpFormatter,
    }
    top = argparse.ArgumentParser(description=__doc__, **text)
    actions = top.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="print the findings, promote first, archived last")
    parser = actions.add_parser("record", help="record one occurrence", **text)
    parser.add_argument("--name", type=valid_name, required=True)
    parser.add_argument(
        "--kind", choices=["bug", "leftover", "rule", "pattern"], required=True
    )
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--file", required=True)
    parser.add_argument("--line", type=int, required=True)
    parser.add_argument("--command", dest="ran", metavar="COMMAND", required=True)
    parser.add_argument(
        "--output-file", dest="output", metavar="FILE", type=read_output, required=True
    )
    parser.add_argument("--found-in", type=valid_found_in)
    parser.add_argument("--dry-run", action="store_true", help="read and print only")
    args = top.parse_args(argv)
    if args.action == "record" and args.kind == "pattern":
        if args.name in ITEM.findall(REVIEW.read_text("utf-8")):
            parser.error(
                f"--kind pattern: REVIEW.md lists {args.name}, "
                "and a listed item is a finding of the PR"
            )
    return args


def note(args: argparse.Namespace) -> str:
    text = cleaned(args.ran, args.output)
    file = with_stand_ins(args.file, machine_folders())
    fence = "`" * max([3, *(len(run) + 1 for run in re.findall("`+", text))])
    machine = f"pr={args.pr} file={file} line={args.line} kind={args.kind}"
    found = f"#{args.pr}"
    if args.found_in:
        machine += f" found={args.found_in}"
        found = f"{args.found_in.replace('-', ' ')} of {found}"
    where = f"Found in {found} at `{file}:{args.line}` ({args.kind}):"
    return f"<!-- occurrence {machine} -->\n{where}\n\n{fence}\n{text}\n{fence}\n"


def ask(gh: Callable[..., str], query: str, *variables: str) -> dict[str, Any]:
    given = ("owner={owner}", "repo={repo}", *variables)
    fields = [part for variable in given for part in ("-F", variable)]
    found = gh("api", "graphql", "-f", f"query={query}", *fields)
    return json.loads(found)["data"]


def listed(gh: Callable[..., str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = {"hasNextPage": True, "endCursor": "null"}
    while page["hasNextPage"]:
        found = ask(gh, LIST, f"after={page['endCursor']}")["repository"]["issues"]
        items += found["nodes"]
        page = found["pageInfo"]
    return sorted(items, key=lambda item: item["number"])


def read(gh: Callable[..., str], item: dict[str, Any], whole: bool = True) -> Issue:
    number, title, url = str(item["number"]), item["title"], item["url"]
    comments = item.get("comments")
    if not comments or (whole and comments["pageInfo"]["hasNextPage"]):
        item |= json.loads(gh("issue", "view", number, "--json", "body,comments"))
        comments = {"nodes": item["comments"]}
    texts = [text["body"] for text in (item, *comments["nodes"])]
    prs = frozenset(int(pr) for text in texts for pr, _ in OCCURRENCE.findall(text))
    found = tuple(text[m.start() :] for text in texts if (m := OCCURRENCE.search(text)))
    labels = frozenset(label["name"] for label in item["labels"]["nodes"])
    is_open, closed = item["state"] == "OPEN", item["closedAt"] or ""
    archived = not is_open and item["stateReason"] != "COMPLETED"
    closings = item.get("timelineItems", {"nodes": []})["nodes"]
    closer = frozenset(pr["number"] for each in closings if (pr := each["closer"]))
    return Issue(
        number, title, url, is_open, archived, closed, closer, labels, prs, found
    )


def find(
    gh: Callable[..., str], name: str, pr: int
) -> tuple[dict[str, Any], str | None, list[Issue]]:
    """The repository, with its newest findings and what the account may do in it, when
    the PR was merged, and the issues with the title, lowest number first.

    The search sees a new issue, or a label that left, only a while later: the newest
    findings come in the same call, and the labels an issue has now count. A search with
    more results than it gave can leave the title out, so then the whole list is read.
    Under an old name of the repository the search is empty, so there the call fails.
    The PR comes by its address, which gives null for a number that is no PR here, such
    as an issue: a lookup by number fails the whole call. Only the search gives the PR
    that closed an issue: asked of the newest findings too, it doubles the time of the
    call, and an issue the search does not see yet is too new to be closed.

    GitHub lists a new issue only seconds later, so two records of a new name can
    each create one. The lowest number is the finding; the others are its twins.

    A record needs every comment only to decide the label promote or to copy from a
    twin. A finding that has the label and no twin keeps the comments the search gave.
    """
    title = f"finding: {name}"
    terms = f'repo:{{owner}}/{{repo}} is:issue label:finding in:title "{title}"'
    address = f"https://github.com/{{owner}}/{{repo}}/pull/{pr}"
    data = ask(gh, FIND, f"search={terms}", f"pull={address}")
    repository, search = data["repository"], data["search"]
    capped = search["pageInfo"]["hasNextPage"]
    newest = repository["issues"]["nodes"]
    items = listed(gh) if capped else [*newest, *search["nodes"]]
    same = {
        item["number"]: item
        for item in items
        if item["title"] == title and {"name": "finding"} in item["labels"]["nodes"]
    }
    promoted = [{"name": "promote"} in i["labels"]["nodes"] for i in same.values()]
    whole = promoted != [True]
    merged = data["resource"] and data["resource"]["mergedAt"]
    issues = [read(gh, same[number], whole) for number in sorted(same)]
    return repository, merged, issues


def table(gh: Callable[..., str]) -> list[str]:
    groups: dict[str, list[Issue]] = {}
    for item in listed(gh):
        groups.setdefault(item["title"], []).append(read(gh, item))
    issues = [
        replace(group[0], prs=frozenset(pr for each in group for pr in each.prs))
        for group in groups.values()
    ]
    lines: list[str] = []
    for issue in sorted(
        issues, key=lambda i: (i.archived, "promote" not in i.labels, i.title)
    ):
        count = f"{len(issue.prs)} PR" + "s" * (len(issue.prs) != 1)
        labels = sorted(issue.labels & {"promote", "rule-missed"})
        marks = ["archived"] if issue.archived else labels
        name = issue.title.removeprefix("finding: ")
        lines.append("  ".join([name, count, *marks, issue.url]))
    return lines or ["no findings yet"]


def plan(
    name: str, pr: int, merged: str | None, occurrence: str, issues: list[Issue]
) -> list[Step]:
    title = f"finding: {name}"
    if not issues:
        create = ["issue", "create", "--title", title, "--label", "finding"]
        return [(f"create issue {title}", [*create, "--body", INTRO + occurrence])]
    issue, *twins = issues
    number = issue.number
    steps: list[Step] = []
    missed = not merged or merged > issue.closed or pr in issue.closer
    back = not issue.open and not issue.archived and missed
    if back:
        steps.append((f"reopen issue #{number}", ["issue", "reopen", number]))
    comment = ["issue", "comment", number, "--body", occurrence]
    steps.append((f"comment on issue #{number}", comment))
    have = {text.splitlines()[0] for text in (*issue.occurrences, occurrence)}
    for twin in twins:
        other = twin.number
        for text in twin.occurrences:
            if (marker := text.splitlines()[0]) not in have:
                have.add(marker)
                where = f"{marker.strip('<!-> ')} of issue #{other}"
                copy = ["issue", "comment", number, "--body", text]
                steps.append((f"copy {where} to issue #{number}", copy))
        duplicate = ["issue", "comment", other, "--body", f"Duplicate of #{number}"]
        close = ["issue", "close", other, "--reason", "not planned"]
        unlabel = ["issue", "edit", other, "--remove-label", "finding"]
        steps.append((f"comment Duplicate of #{number} on issue #{other}", duplicate))
        steps.append((f"close issue #{other}", close))
        steps.append((f"remove label finding from issue #{other}", unlabel))
    prs = {pr, *(n for each in issues for n in each.prs)}
    due = {"rule-missed": back, "promote": len(prs) >= 2 and (issue.open or back)}
    for label, now in due.items():
        if now and label not in issue.labels:
            edit = ["issue", "edit", number, "--add-label", label]
            steps.append((f"add label {label} to issue #{number}", edit))
    return steps


def run_gh(*args: str) -> str:
    done = subprocess.run(
        ["gh", *args], stdout=subprocess.PIPE, encoding="utf-8", timeout=GH_TIMEOUT
    )
    done.check_returncode()
    return done.stdout


def main(argv: list[str], gh: Callable[..., str] = run_gh) -> int:
    args = parse(argv)
    if args.action == "list":
        print(*table(gh), sep="\n")
        return 0
    occurrence = note(args)
    repository, merged, issues = find(gh, args.name, args.pr)
    steps = plan(args.name, args.pr, merged, occurrence, issues)
    role = repository["viewerPermission"]
    labels = LABELS if role is None or not repository["issues"]["nodes"] else {}
    if args.dry_run:
        would = [f"would ensure labels {', '.join(labels)}"] if labels else []
        would += [f"would {text}" for text, _ in steps]
        sys.stdout.buffer.write("\n".join([*would, occurrence]).encode())
        return 0
    if role not in {None, *WRITERS}:
        raise SystemExit("this account cannot write to the repository: not recorded")
    for label, (color, about) in labels.items():
        gh("label", "create", label, "--force", "-c", color, "-d", about)
    for text, step in steps:
        print(text, gh(*step).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
