import ast
import re
from pathlib import Path, PurePosixPath

FILES = ".github/workflows/build.yml"
SPEC = Path(__file__).parents[2] / "installer" / "ritmelli.spec"
ISS = SPEC.parent / "ritmelli.iss"
SYNCED = ("pyproject.toml", "uv.lock", ".python-version")
LISTED = re.compile(
    r"^( *)pull_request:\n(?:\1 .*\n)*?(\1 +)paths:.*\n((?:\2 *- .*\n)*)",
    re.MULTILINE,
)
PACKAGE = re.compile(r'collect_\w+\(\s*"ritmelli"')
JOINED = re.compile(r'os\.path\.join\(SPECPATH((?:,\s*(?:os\.pardir|"[^"]*"))*)')
PART = re.compile(r'(os\.pardir)|"([^"]*)"')
SOURCE = re.compile(r'Source: "\.\.\\([^"]+)"')
MESSAGE = (
    "{} is read to build the exe or the setup, and no path here covers it:"
    " a PR that changes only that runs no Build."
)
UNREAD = (
    'installer/ritmelli.spec collects no "ritmelli" package in a form this rule reads,'
    " so it cannot tell what the exe is built from."
)


def packed(spec: str, iss: str) -> list[str]:
    found = ["src/ritmelli/**"]
    for joined in JOINED.finditer(spec):
        path = PurePosixPath("installer")
        for part in PART.finditer(joined[1]):
            path = path.parent if part[1] else path / part[2]
        found.append(path.as_posix() if path.suffix else f"{path}/**")
    found += [source.replace("\\", "/") for source in SOURCE.findall(iss)]
    return [*found, *SYNCED]


def regex(glob: str) -> str:
    return re.escape(glob).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")


def covers(glob: str, item: str) -> bool:
    whole = glob.endswith("**") or not item.endswith("/**")
    return whole and re.fullmatch(regex(glob), item) is not None


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    listed = LISTED.search(source)
    if listed is None:
        return []
    line = source[: listed.start(2)].count("\n") + 1
    spec = SPEC.read_text("utf-8")
    if PACKAGE.search(spec) is None:
        return [(line, UNREAD)]
    globs = [glob.strip("'\"") for glob in re.findall(r"- (.+)", listed[3])]
    return [
        (line, MESSAGE.format(item))
        for item in packed(spec, ISS.read_text("utf-8"))
        if not any(covers(glob, item) for glob in globs)
    ]
