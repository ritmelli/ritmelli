"""Items 1, 3 and 5 of the proof card, the plant of the update round, and item 6 on Windows. Each scratch copy is a new
worktree of the commit it names, and the child runs the code of that copy."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HEAD = "dd0abb0cd483c2c7ebcc37c77ac4385648929331"
BASE = "ca1b6c7bb2b81686f7645ac984bc7ef9020b99c9"
ROOT = Path(__file__).resolve().parents[1]
APP = "src/ritmelli/app.py"
SOURCE = "src/ritmelli/sources/youtube/source.py"
CHANGER = "src/ritmelli/ports/voice_changer/child.py"
SECRET = "Nome Secreto"
VIDEO = "dQw4w9WgXcQ"
OFFLINE = (
    f"ERROR: [youtube] {VIDEO}: Unable to download API page: <urlopen error [Errno 11001]"
    " getaddrinfo failed> (caused by URLError(gaierror(11001, 'getaddrinfo failed')))"
)
LIMIT = f"ERROR: [youtube] {VIDEO}: HTTP Error 429: Too Many Requests"
BOT = f"ERROR: [youtube] {VIDEO}: Sign in to confirm you're not a bot"
PLANTED = '''
def _planted_value(_: Mapping[str, Any], __: Progress) -> object:
    raise ValueError("Nome Secreto")


def _planted_download(request: Mapping[str, Any], _: Progress) -> object:
    from yt_dlp.utils import DownloadError

    raise DownloadError(request["text"])


def _planted_outside(_: Mapping[str, Any], __: Progress) -> object:
    import planted_outside

    return planted_outside.fails()


def _planted_crash(_: Mapping[str, Any], __: Progress) -> object:
    import faulthandler

    return faulthandler._sigsegv()


'''
ROWS = """    "planted_value": _planted_value,
    "planted_download": _planted_download,
    "planted_outside": _planted_outside,
    "planted_crash": _planted_crash,
"""
TABLE = "ANSWERS: dict[str, Answer] = {\n"
wrong: list[str] = []
work = Path(tempfile.mkdtemp(prefix="card-")).resolve()
outside = work / "outside"
outside.mkdir()
(outside / "planted_outside.py").write_text(
    f'def fails():\n    raise ValueError("{SECRET}")\n', "utf-8"
)


def check(holds: bool, what: str) -> None:
    print(f"  {'ok   ' if holds else 'WRONG'} {what}", flush=True)
    if not holds:
        wrong.append(what)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def copy(name: str, commit: str) -> Path:
    git("worktree", "add", "-q", "--detach", str(work / name), commit)
    return work / name


def environment(tree: Path) -> dict[str, str]:
    paths = os.pathsep.join((str(tree / "src"), str(outside)))
    return os.environ | {"PYTHONPATH": paths, "PYTHONIOENCODING": "utf-8"}


def ask(tree: Path, line: str) -> tuple[int, list[str], list[str]]:
    command = [sys.executable, "-m", "ritmelli.app", "--source", "youtube"]
    ran = subprocess.run(
        command,
        input=f"{line}\n".encode(),
        capture_output=True,
        cwd=work,
        env=environment(tree),
        timeout=90,
    )
    out, err = (each.decode("utf-8", "replace").splitlines() for each in (ran.stdout, ran.stderr))
    return ran.returncode, out, err


def faults(lines: list[str]) -> list[dict]:
    return [json.loads(each.partition(" ")[2]) for each in lines if each.startswith("fault ")]


def frames(fault: dict) -> str:
    return " > ".join(f"{each['file']}:{each['line']}" for each in fault["fault"]["frames"])


def where_the_code_runs(tree: Path) -> None:
    said = subprocess.run(
        [sys.executable, "-c", "import ritmelli.app; print(ritmelli.app.__file__)"],
        capture_output=True, cwd=work, env=environment(tree), text=True, check=True,
    ).stdout.strip()
    check(Path(said).resolve() == (tree / APP).resolve(), f"the child runs the app.py of the copy {tree.name}")


def item_1() -> None:
    print("== ITEM 1")
    for name, commit in (("head", HEAD), ("main", BASE)):
        tree = copy(name, commit)
        where_the_code_runs(tree)
        code, out, err = ask(tree, "x")
        print(f"  {name} ({commit[:7]}): exit {code}, {len(out)} lines out, {len(err)} lines err")
        if name == "head":
            print(f"  | {err[0][:400]}")
            told = faults(err)
            check(code == 70, "the head exits with 70")
            check(len(err) == 1 and len(told) == 1, "its stderr is one fault line, and nothing else")
            files = [each["file"] for each in told[0]["fault"]["frames"]]
            check(told[0]["fault"]["type"] == "JSONDecodeError", "it is a JSONDecodeError")
            check("sources/child.py" in files, "sources/child.py is among its frames")
        else:
            for line in (err[0], "...", err[-1]):
                print(f"  | {line}")
            check(code == 1, "main exits with 1")
            check(err[0].startswith("Traceback (most recent"), "main prints a traceback")
            check(not faults(err), "main writes no fault line")


def planted(name: str) -> tuple[Path, int]:
    tree = copy(name, HEAD)
    path = tree / SOURCE
    text = path.read_text("utf-8")
    if text.count(TABLE) != 1:
        raise SystemExit("ANSWERS is not where the plant goes")
    text = text.replace(TABLE, PLANTED + TABLE + ROWS)
    path.write_text(text, "utf-8", newline="\n")
    line = text.splitlines().index(f'    raise ValueError("{SECRET}")') + 1
    return tree, line


def item_3() -> None:
    print("== ITEM 3")
    tree, line = planted("planted")
    where_the_code_runs(tree)
    asked = {
        "the first operation": {"op": "planted_value"},
        "a search with no text": {"op": "search"},
        "no network": {"op": "planted_download", "text": OFFLINE},
        "HTTP Error 429: Too Many Requests": {"op": "planted_download", "text": LIMIT},
        "Sign in to confirm you're not a bot": {"op": "planted_download", "text": BOT},
    }
    types = ["ValueError", "KeyError", *["DownloadError"] * 3]
    answers = {}
    for (name, request), kind in zip(asked.items(), types, strict=True):
        code, out, err = ask(tree, json.dumps({"id": 1, **request}))
        answers[name] = code, out
        told = faults(err)
        check(len(told) == 1 and len(err) == 1, f"{name}: one fault line, and nothing else in the stderr")
        fault = told[0]
        print(f"  | exit {code}, {fault['fault']['type']}, opens {fault['opens']}, {frames(fault)}")
        print(f"  | answer {out[0][:200]}")
        check(fault["fault"]["type"] == kind, f"{name}: a {kind}")
        check(fault["opens"] is (kind == "KeyError"), f"{name}: opens is {kind == 'KeyError'}")
        secrets = [SECRET, VIDEO, "getaddrinfo", "Too Many", "not a bot", str(work)]
        check(not [each for each in secrets if each in err[0]], f"{name}: no text of the error, no link and no folder")
        if kind == "ValueError":
            last = fault["fault"]["frames"][-1]
            place = last["file"], last["line"]
            check(place == ("sources/youtube/source.py", line), f"the last frame is the raise, at line {line}")
    code, _, err = ask(tree, json.dumps({"id": 1, "op": "planted_outside"}))
    last = faults(err)[0]["fault"]["frames"][-1]
    print(f"  | planted outside src/ritmelli/: {last}")
    check(last["file"] == "other" and SECRET not in err[0], "an operation planted outside reads other")
    code, _, err = ask(tree, json.dumps({"id": 1, "op": "planted_crash"}))
    print(f"  | beyond the card, a native crash: exit {code}, {err[0]!r}, {[each for each in err if '_planted_crash' in each]}")
    check(code != 0 and any("in _planted_crash" in each for each in err), "a native crash writes the line it was on")

    print("  -- the same five requests with the app.py of main")
    (tree / APP).write_bytes(git("show", f"{BASE}:{APP}"))
    now = git("show", f"origin/main:{APP}")
    check(git("show", f"{BASE}:{APP}") == now, "the app.py of the merge base is the one main has now")
    for name, request in asked.items():
        code, out, err = ask(tree, json.dumps({"id": 1, **request}))
        check(not faults(err) and not err, f"{name}: no fault line, and an empty stderr")
        check((code, out) == answers[name], f"{name}: the same answer and exit code as on the head")


def broken(name: str, file: str) -> Path:
    tree = copy(name, HEAD)
    path = tree / file
    path.write_text("raise OSError\n" + path.read_text("utf-8"), "utf-8", newline="\n")
    return tree


def driver(script: str, tree: Path) -> None:
    for how in ("ends", "sleeps"):
        ran = subprocess.run(
            [sys.executable, str(ROOT / "proof" / script), how],
            cwd=work, env=environment(tree), capture_output=True, timeout=300,
        )
        print(ran.stdout.decode("utf-8", "replace"), end="")
        err = ran.stderr.decode("utf-8", "replace").splitlines()
        for line in err:
            print(f"  | stderr: {line[:330]}")
        check(ran.returncode == 0, f"{script} {how}: exit {ran.returncode}")
        if script == "voice.py" and how == "ends":
            told = [each for each in err if ": fault {" in each]
            check(len(told) == 1, "one fault line goes to the stderr of the app")


def tests(tree: Path, name: str) -> tuple[int, list[str]]:
    paths = ["src/ritmelli/app_modes_test.py", "src/ritmelli/app_child_test.py"]
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", *paths],
        cwd=tree, env=environment(tree), capture_output=True, timeout=300,
    )
    said = ran.stdout.decode("utf-8", "replace").splitlines()
    failed = [each for each in said if each.startswith("FAILED ")]
    print(f"  | {name}: exit {ran.returncode}, {said[-1] if said else ran.stderr[-400:]!r}")
    for each in failed:
        print(f"  |   {each[:260]}")
    return ran.returncode, failed


def plant_of_the_round() -> None:
    print("== THE PLANT: return RAISED replaced by raise in _unattended")
    tree = copy("raises", HEAD)
    where_the_code_runs(tree)
    code, failed = tests(tree, "the head as it is")
    check(code == 0 and not failed, "with no plant, both test files pass")
    path = tree / APP
    text = path.read_text("utf-8")
    check(text.count("        return RAISED\n") == 1, "one line returns RAISED")
    path.write_text(text.replace("        return RAISED\n", "        raise\n"), "utf-8", newline="\n")
    code, failed = tests(tree, "with the plant")
    name = "test_a_round_that_breaks_before_it_starts_fails_and_the_state_says_where"
    check(code == 1 and any(name in each for each in failed), f"with the plant, {name} fails")


try:
    print(f"== {sys.platform}, Python {sys.version.split()[0]}; head {HEAD}, merge base {BASE}")
    print(f"   main is {git('rev-parse', 'origin/main').decode().strip()}")
    added = git("diff", "--name-only", HEAD, "HEAD").decode().split()
    check(all(each.startswith(("proof/", "src/ritmelli/machine/aaa_proof_test.py")) for each in added), f"this tree is the head plus {added}")
    item_1()
    item_3()
    plant_of_the_round()
    print("== ITEM 5")
    tree = broken("source-ends", SOURCE)
    where_the_code_runs(tree)
    driver("source.py", tree)
    if sys.platform == "win32":
        print("== ITEM 6")
        tree = broken("voice-ends", CHANGER)
        where_the_code_runs(tree)
        driver("voice.py", tree)
finally:
    for each in work.iterdir():
        if (each / ".git").exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(each)], cwd=ROOT, check=False)
    shutil.rmtree(work, ignore_errors=True)
print(f"== {'ALL OK' if not wrong else f'WRONG: {wrong}'}")
sys.exit(bool(wrong))
