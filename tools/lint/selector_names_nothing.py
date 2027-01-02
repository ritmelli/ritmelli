import ast
import re
from pathlib import Path

REPO = Path(__file__).parents[2]
FILES = "ui/src/**/*.*s"
PAGE = ("ui/index.html", "ui/src/**/*.js")
QUOTED = r""""(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'"""
HOLE = r"(?:[^`{}]|`[^`]*`)"
TEMPLATE = rf"`(?:\\.|\$\{{(?:{HOLE}|\{{{HOLE}*+\}})*+\}}|[^`\\])*+`"
STRING = rf"(?:{QUOTED}|{TEMPLATE})"
PROSE = re.compile(rf"({STRING})|new Error\({STRING}|//.*|/\*[\s\S]*?\*/")
FINDERS = "getElementById|removeAttribute|querySelector(?:All)?|closest|matches"
SEARCH = re.compile(rf"(?:{FINDERS})\(\s*{STRING}")
CLASS = re.compile(rf"class[\w.]*[:=( ]+{STRING}")
PRELUDE = re.compile(r"(?<![^{};])[^{};]++(?=\{)")
NAME = re.compile(r"(?:\.|\[(?=data-)|(?=#))(#?[a-z][\w-]*+)(?!\})")
WORD = r"""(?<![^\s"'`}])-*\w[\w-]*(?![^\s"'`>=$])"""
DATASET = re.compile(r"(?<=dataset\.)\w+|(?<=dataset, \{)[^}]*")
MESSAGE = (
    "no script of ui/src or index.html makes {}, so this selector matches nothing."
    " Write the name it has there now, or delete the selector."
)


def without_prose(source: str) -> str:
    return PROSE.sub(lambda c: c[1] or "\n" * c[0].count("\n"), source)


def words(script: str) -> set[str]:
    found = re.findall(WORD, " ".join(re.findall(STRING, script)))
    if "Object.entries(" in script:
        found += re.findall(r"\w+(?=:)", script)
    return {re.sub("^(?=-)|(?<=-)$", r"[\\w-]+", word) for word in found}


def made(page: list[str]) -> re.Pattern[str]:
    found: set[str] = set()
    for script in (SEARCH.sub("", without_prose(source)) for source in page):
        found |= words(script) | {"#" + w for w in words(CLASS.sub("", script))}
        for key in re.findall(r"\w+", " ".join(DATASET.findall(script))):
            found.add("data-" + re.sub("([A-Z])", r"-\1", key).lower())
    return re.compile("|".join(found))


MADE = made([p.read_bytes().decode() for files in PAGE for p in REPO.glob(files)])


def check(path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    source = without_prose(source)
    found = list(PRELUDE.finditer(source)) if path.suffix == ".css" else []
    hits: list[tuple[int, str]] = []
    for each in [*found, *SEARCH.finditer(source)]:
        selector = re.sub(r"getElementById\(.", "#", each[0])
        selector = re.sub(r"=[^\]]*|\$\{[^}]*", "", selector)
        for name in NAME.finditer(selector):
            if not MADE.fullmatch(name[1]):
                line = (source[: each.start()] + selector[: name.end()]).count("\n")
                hits.append((line + 1, MESSAGE.format(name[1])))
    return hits
