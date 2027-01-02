"""Why the script of the card cannot give the access back, and which refusal can be undone."""
import os, subprocess, sys, tempfile
from pathlib import Path

E = "*S-1-1-0"


def icacls(*args):
    done = subprocess.run(["icacls", *map(str, args)], capture_output=True, text=True, errors="replace")
    return done.returncode, (done.stdout + done.stderr).strip()


def look(call):
    try:
        return f"answers {call()}"
    except OSError as error:
        return f"raises {type(error).__name__} winerror={error.winerror}"


def probe(top, rights):
    other = top / "other"
    here = other / "library"
    here.mkdir(parents=True)
    (here / "a.webm").write_bytes(b"x")
    print("  ACL before:", icacls(other)[1].replace(str(other), "").split("\n\n")[0].split())
    print("  deny:", icacls(other, "/deny", f"{E}:{rights}")[0])
    for name, call in (("is_dir", here.is_dir), ("listdir", lambda: os.listdir(here)), ("open", lambda: open(here / "a.webm").read())):
        print(f"  {name} under the refusal {look(call)}")
    print("  /remove:d:", icacls(other, "/remove:d", E))
    print("  listdir after it", look(lambda: os.listdir(here)))


for rights in ("(OI)(CI)(RX)", "(OI)(CI)(RD,X,RA,REA)"):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
        print(f"{rights}, in a folder of tempfile:")
        probe(Path(made), rights)
    plain = Path(os.environ["RUNNER_TEMP"]) / f"plain{len(rights)}"
    plain.mkdir()
    print(f"{rights}, in a folder of a plain mkdir:")
    probe(plain, rights)
