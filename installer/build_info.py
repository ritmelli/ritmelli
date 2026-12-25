"""build-info.json: what one build of ritmelli.exe is, for the pipeline that publishes
it and for the test manifest of the crossing. The modules, the modes and what the
update trusts come from inside the frozen exe, by its --describe: they are what the
exe will do, not what the source says. An exe that lost a module of the package or a
mode of app.py is refused, and so is one frozen from another commit, one whose
--contract is not that of the source, one whose modules.txt is not the list of the
binaries next to it, and a filter DLL with no debug id.

    build_info.py sources <file>
        writes the sources digest to file, for _internal\\microfone\\micfx.sources
    build_info.py <describe.json> <build-info.json> <ritmelli.exe> <artifact>...
        writes build-info.json from what the exe described and the folder it is in, or
        exits with 1
    build_info.py contract <the exe's contract.json> <the source's contract.json>
        exits with 1 naming the first place where the two differ
"""

import configparser
import hashlib
import json
import pkgutil
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import ritmelli
from ritmelli.app import MODES
from ritmelli.machine.build import channel_of
from ritmelli.machine.dll_identity import identity

ROOT = Path(__file__).resolve().parent.parent
FORMAT = 1
GIT_TIMEOUT = 60.0


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=GIT_TIMEOUT,
    ).stdout


def sources_digest() -> str:
    """A sha256 of the git blob lines at the top of filter/apo/, in name order. A blob
    id is of the content as stored: the line endings of the checkout do not change it,
    and neither does the version the build writes into the DLL. The mic setup copies
    the DLL only when the digest changes, so the sound stops only then."""
    lines = git("ls-tree", "HEAD", "--", "filter/apo/").splitlines()
    blobs = [line for line in lines if line.split()[1] == "blob"]
    return hashlib.sha256("".join(f"{line}\n" for line in blobs).encode()).hexdigest()


def source_modules() -> list[str]:
    """The modules of the package, as the recipe freezes them: without the tests."""
    pytest_ini = configparser.ConfigParser()
    pytest_ini.read(ROOT / "pytest.ini", encoding="utf-8")
    tests = pytest_ini["pytest"]["python_files"].split()
    names = [m.name for m in pkgutil.walk_packages(ritmelli.__path__, "ritmelli.")]
    return sorted(
        n
        for n in names
        if not any(fnmatchcase(f"{n.split('.')[-1]}.py", t) for t in tests)
    )


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_binaries(app: Path) -> None:
    """modules.txt names each binary the recipe froze. A DLL that another program puts
    in the app folder later is not in it."""
    listed = {*(app / "_internal" / "modules.txt").read_text("ascii").splitlines()}
    suffixes = (".dll", ".pyd", ".exe")
    built = {p.name for p in app.rglob("*") if p.suffix.lower() in suffixes}
    if built != listed:
        sys.exit(
            f"not in modules.txt: {[*built - listed]}; "
            f"only in modules.txt: {[*listed - built]}"
        )


def filter_dll(path: Path) -> dict[str, Any]:
    dll = identity(path)
    if dll is None or dll.debug_id is None:
        sys.exit(f"{path.name} has no debug id, so no .pdb gives the line of its crash")
    return dll._asdict()


def build_info(described: dict[str, Any], artifacts: list[Path]) -> dict[str, Any]:
    modules, modes, source = described["modules"], described["modes"], source_modules()
    if modules != source:
        sys.exit(
            f"only in the source: {sorted(set(source) - set(modules))}; "
            f"only in the exe: {sorted(set(modules) - set(source))}"
        )
    if modes != sorted(MODES):
        sys.exit(f"the exe has the modes {modes}, app.py has {sorted(MODES)}")
    commit = git("rev-parse", "HEAD").strip()
    if described["commit"] != commit:
        sys.exit(f"the exe is of the commit {described['commit']}, not {commit}")
    app = artifacts[0].parent
    check_binaries(app)
    version = described["version"]
    return {
        "format": FORMAT,
        "version": version,
        "commit": commit,
        "channel": channel_of(version),
        "artifacts": {
            path.name: {"sha256": sha256(path), "size": path.stat().st_size}
            for path in artifacts
        },
        "modules": modules,
        "modes": modes,
        "updater": described["updater"],
        "filter_sources": sources_digest(),
        "filter": {
            name: filter_dll(app / "_internal" / "microfone" / name)
            for name in ("micfx.dll", "voz.dll")
        },
    }


def compare(exe: dict[str, Any], source: dict[str, Any], where: str) -> None:
    for key in sorted(exe.keys() | source.keys()):
        place = f"{where}{key}"
        if key not in exe:
            sys.exit(f"the exe's contract lacks {place}")
        if key not in source:
            sys.exit(f"the source's contract lacks {place}")
        mine = json.dumps(exe[key])
        theirs = json.dumps(source[key])
        if mine == theirs:
            continue
        if isinstance(exe[key], dict):
            compare(exe[key], source[key], f"{place}.")
        else:
            sys.exit(f"{place} differs: {mine} in the exe, {theirs} in the source")


def main(args: list[str]) -> None:
    if len(args) == 2 and args[0] == "sources":
        Path(args[1]).write_text(sources_digest(), encoding="ascii")
    elif len(args) == 3 and args[0] == "contract":
        exe, source = (json.loads(Path(arg).read_text("utf-8")) for arg in args[1:])
        compare(exe, source, "")
    elif len(args) >= 3:
        described = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        info = build_info(described, [Path(arg) for arg in args[2:]])
        Path(args[1]).write_text(json.dumps(info, indent=1), encoding="utf-8")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
