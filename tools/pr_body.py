import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

from check import git

REQUEST = re.compile(r"Type [1-4]: \S")
COMMENT = re.compile(r"<!--.*-->")
REVIEW = re.compile(r"^## Review$(.*?)(?:^## |\Z)", re.MULTILINE | re.DOTALL)
PC_PATH = re.compile(r"[\\/](?:home|Users)[\\/]+\w|[A-Z0-9]{6}~\d")
NOT_ASKED = (
    'a core PR names who asked for it on the first line after "Kind: core":'
    ' "Type 1: " to "Type 4: ", as "Core" in docs/CONTRIBUTING.md says'
)
NO_REVIEW = 'the PR body has no "## Review" section: the review rounds go under it'
NO_ROUND = (
    '"## Review" has no "Round {0}" line: a PR has {1} review rounds,'
    " as review.toml says"
)
OPEN = '"## Review" has no "No open findings." line: write it once no finding is open'
ON_A_PC = (
    'line {}: a local path of a PC, see "Never in the body" in docs/CONTRIBUTING.md'
)
SUMMARY = "the summary"
KNOWN_LIMITS = "## Known limits"
SECTIONS = ("## What was cut", KNOWN_LIMITS, "## Proof", "## Review")
LIMITED = (SUMMARY, KNOWN_LIMITS)
LINES = 6
CHARACTERS = 240
UNCOUNTED = re.compile(rf"{COMMENT.pattern}|{REQUEST.pattern}|(?:Closes|Refs) #")
NO_SECTION = "line {}: a section that the body does not have"
TOO_LONG = "line {}: {} characters in {}, the limit is {}"
TOO_MANY = "{} has {} lines, the limit is {}"
GUIDE = ', see "Its body" in docs/CONTRIBUTING.md'


def broken(body: str, rounds: int) -> list[str]:
    kind, *rest = body.split("\n")
    written = (line for line in rest if line.strip() and not COMMENT.fullmatch(line))
    asked = kind != "Kind: core" or REQUEST.match(next(written, ""))
    found: list[str] = [] if asked else [NOT_ASKED]
    found += [
        ON_A_PC.format(n)
        for n, line in enumerate(body.split("\n"), 1)
        if PC_PATH.search(line)
    ]
    review = REVIEW.search(body)
    if review is None:
        return [*found, NO_REVIEW]
    lines = review[1].split("\n")
    for n in range(1, rounds + 1):
        if not any(re.match(rf"Round {n}\b", line) for line in lines):
            found.append(NO_ROUND.format(n, rounds))
    if not any(line.startswith("No open findings") for line in lines):
        found.append(OPEN)
    return found


def past_the_limits(body: str) -> list[str]:
    found: list[str] = []
    counted: Counter[str] = Counter()
    section, code = SUMMARY, False
    for n, line in enumerate(body.split("\n")[1:], 2):
        text = line.strip()
        code ^= text.startswith("```")
        if text.startswith("## ") and not code:
            section = text
            if text not in SECTIONS:
                found.append(NO_SECTION.format(n))
        elif text and section in LIMITED and not UNCOUNTED.match(text):
            counted[section] += 1
            if len(text) > CHARACTERS:
                found.append(TOO_LONG.format(n, len(text), section, CHARACTERS))
    for name, lines in counted.items():
        if lines > LINES:
            found.append(TOO_MANY.format(name, lines, LINES))
    return [line + GUIDE for line in found]


def left_with_the_limits(base: str, head: str) -> bool:
    own = git(Path(), "rev-list", "--first-parent", head, f"^{base}").split()
    return KNOWN_LIMITS in git(Path(), "show", f"{own[-1]}^:tools/pr_body.py")


def main(path: str, base: str, head: str) -> int:
    with open(path, "rb") as file:
        rounds = tomllib.load(file)["rounds"]
    body = sys.stdin.buffer.read().decode().replace("\r", "")
    found = broken(body, rounds)
    if left_with_the_limits(base, head):
        found += past_the_limits(body)
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
