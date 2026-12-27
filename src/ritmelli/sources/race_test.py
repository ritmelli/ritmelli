"""Throwaway. On Windows: a child opened through the launcher of a virtual environment that gets its job late, the
steps of its open that fail, and the time of an open. PYTHONPATH says which tree runs.
python race_test.py race | fails | times"""
import ctypes, os, statistics, subprocess, sys, tempfile, time
from ctypes import wintypes
from pathlib import Path
from queue import SimpleQueue

import pytest

HELD = "acedf8f327c9a5a899a35492852da9c23dab637f"
CHILD = """
import subprocess, sys, tempfile
print("up", flush=True)
for line in sys.stdin:
    program = line.strip()
    if program == "echo": print("echoed", flush=True); continue
    argv = [program, "--headless=new", "--no-first-run", "--remote-debugging-port=0", "--user-data-dir=" + tempfile.mkdtemp(), "about:blank"]
    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("runs", flush=True)
"""
BASE = getattr(sys, "_base_executable", sys.executable)


def listed():
    from ritmelli.machine.processes import _Entry
    kernel = ctypes.WinDLL("kernel32"); kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    handle, entry, found = ctypes.c_void_p(kernel.CreateToolhelp32Snapshot(2, 0)), _Entry(), {}
    entry.dwSize = ctypes.sizeof(_Entry); more = kernel.Process32FirstW(handle, ctypes.byref(entry))
    while more:
        found[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile.lower()); more = kernel.Process32NextW(handle, ctypes.byref(entry))
    kernel.CloseHandle(handle); return found


def under(roots, found, apart=()):
    """The roots and what they opened, also when a root is gone, with none of the processes of apart."""
    tree = set(roots)
    while more := {each for each, (parent, _) in found.items() if parent in tree and each not in tree and each not in apart}: tree |= more
    return tree


def started(pid):
    """When a process started, in seconds of the clock of time.time()."""
    kernel, times = ctypes.WinDLL("kernel32"), [wintypes.FILETIME() for _ in range(4)]
    handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))
    if not kernel.GetProcessTimes(handle, *map(ctypes.byref, times)): return 0.0
    kernel.CloseHandle(handle)
    return ((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime) / 1e7 - 11644473600


def told(names): return ", ".join(f"{names.count(name)} {name}" for name in sorted({*names})) or "nothing"


def app(program):
    """The app. Its child gets the job once the launcher has started the interpreter, or after 3 s when it does not."""
    from ritmelli.ports.process import child
    seen, heard, real = [], SimpleQueue(), child.windows_job
    def late(pid):
        end = time.monotonic() + 3
        while time.monotonic() < end and not seen:
            found = listed()
            seen.extend(each for each in under([pid], found) - {pid} if found[each][1] == "python.exe")
            time.sleep(0.01)
        return real(pid)
    child.windows_job = late
    made = child.open_child([sys.argv[3], "-c", CHILD], heard.put, lambda line: print("said", line, flush=True), None)
    heard.get(timeout=20); made.send(program); heard.get(timeout=20)
    print("ready", made.pid, type(made.target).__name__, "UP" if seen else "NOT up", flush=True)
    if sys.stdin.readline() == "kill\n": made.kill()
    time.sleep(30)


def case(program, ending):
    import ritmelli
    apart, began, tree = {*listed()}, time.time(), set()
    paths = [str(Path(ritmelli.__file__).parents[1]), *(each for each in sys.path[1:] if each)]
    opened = subprocess.Popen([BASE, "-u", __file__, "app", program, sys.executable], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, env=os.environ | {"PYTHONPATH": os.pathsep.join(paths)})
    try:
        line = opened.stdout.readline()
        if not line.startswith("ready"): opened.kill(); print("RACE NOT READY", line, opened.stdout.read()[-1500:]); return None
        _, pid, target, up = line.strip().split(maxsplit=3)
        time.sleep(1.5); before = listed(); tree = under([int(pid)], before, apart)
        ran = [before[each][1] for each in tree if each in before]
        if ending == "kill": opened.stdin.write("kill\n"); opened.stdin.flush()
        else: opened.kill()
        time.sleep(3); now = listed(); tree = under(tree, now, apart)
        stay = [each for each in tree if each in now and before.get(each, now[each]) == now[each]]
        left = [now[each][1] for each in stay]
        print(f"RACE job late | {ending} | the interpreter was {up} before the job | target {target} | running before the end: {told(ran)} | left 3 s after: {told(left)}", flush=True)
        for each in stay: print(f"     {now[each][1]} {each}, parent {now[each][0]}, started {started(each) - began:.1f} s after the case began", flush=True)
        return up, left
    finally:
        opened.kill()
        for each in tree: subprocess.run(["taskkill", "/F", "/PID", str(each)], capture_output=True)


def race():
    from ritmelli.ports.process import child
    from ritmelli.sources.youtube import attested
    waits, wrong = hasattr(child, "CREATE_SUSPENDED"), []
    for ending in ("kill", "app process killed") * 2:
        got = case(str(attested.edge()), ending)
        good = got is not None and (got == ("NOT up", []) if waits else got[0] == "UP" and "msedge.exe" in got[1])
        if not good: wrong.append((ending, got))
    return wrong


def fails():
    from ritmelli.ports.process import child, windows_job
    popen, real, wrong = subprocess.Popen, child.windows_job, []
    def between(_): raise RuntimeError("between the open and the let go")
    for what in ("the job refused by Windows", "an exception between", "the let go refused by Windows"):
        opened, heard, apart, said, live = [], SimpleQueue(), {*listed()}, "", set()
        def spy(*args, **options): opened.append(popen(*args, **options)); return opened[-1]
        subprocess.Popen = spy
        rights = windows_job.PROCESS_TERMINATE_AND_SET_QUOTA, windows_job.PROCESS_SUSPEND_RESUME
        if what == "the job refused by Windows": windows_job.PROCESS_TERMINATE_AND_SET_QUOTA = 0x1000
        if what == "an exception between": child.windows_job = between
        if what == "the let go refused by Windows": windows_job.PROCESS_SUSPEND_RESUME = 0x1000
        try:
            made = child.open_child([sys.executable, "-c", CHILD], heard.put, lambda _: None, None)
            first = heard.get(timeout=10); made.send("echo"); answer = heard.get(timeout=10)
            found = listed(); live = under([made.pid], found, apart)
            said = f"opened, target {type(made.target).__name__}, said {first!r}, answered {answer!r}, running {told([found[each][1] for each in live])}"
            made.kill(); said += f", exit code after the kill {made.wait(5)}"
            good = type(made.target) is int and (first, answer) == ("up", "echoed")
        except Exception as error:
            said, good = f"the open raised {type(error).__name__}: {error}", what != "the job refused by Windows"
        finally:
            subprocess.Popen, child.windows_job = popen, real
            windows_job.PROCESS_TERMINATE_AND_SET_QUOTA, windows_job.PROCESS_SUSPEND_RESUME = rights
        time.sleep(1); now = listed()
        left = [now[each][1] for each in under(live | {each.pid for each in opened}, now, apart) if each in now]
        pipes = [pipe.closed for each in opened for pipe in (each.stdin, each.stdout, each.stderr)]
        print(f"FAILS {what} | {said} | exit codes {[each.poll() for each in opened]}, its three pipes closed: {pipes} | left 1 s after: {told(left)}", flush=True)
        if not good or left or len(opened) != 1: wrong.append(what)
    return wrong


def times():
    from ritmelli.ports.process import child
    for name, python in (("through the launcher", sys.executable), ("the interpreter itself", BASE)):
        opens, first = [], []
        for turn in range(33):
            heard = SimpleQueue(); began = time.perf_counter()
            made = child.open_child([python, "-c", "print(1, flush=True); import sys; sys.stdin.read()"], heard.put, lambda _: None, None)
            took = time.perf_counter() - began; heard.get(timeout=10); up = time.perf_counter() - began; made.kill(); made.wait(5)
            if turn > 2: opens.append(took); first.append(up)
        print(f"TIMES {name} | open: median {statistics.median(opens) * 1000:.1f} ms, max {max(opens) * 1000:.1f} ms | first line: median {statistics.median(first) * 1000:.0f} ms | {len(opens)} opens", flush=True)
    return []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.timeout(400)
def test_the_race_the_steps_that_fail_and_the_time_of_an_open(capfd, tmp_path):
    root, held = Path(__file__).parents[3], tmp_path / "held"
    with capfd.disabled():
        print(flush=True)
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", HELD], cwd=root, check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(held), HELD], cwd=root, check=True)
        codes = []
        for tree, what in ((held, "race"), (root, "race"), (root, "fails"), *((held, "times"), (root, "times")) * 2):
            print(f"--- {'the held head, ' + HELD[:7] if tree == held else 'the head'}", flush=True)
            env = os.environ | {"PYTHONPATH": str(tree / "src")}
            codes.append(subprocess.run([sys.executable, "-u", __file__, what], env=env, cwd=root).returncode)
        subprocess.run(["git", "worktree", "remove", "--force", str(held)], cwd=root)
    assert not any(codes)


if __name__ == "__main__":
    if sys.argv[1] == "app": app(sys.argv[2])
    else:
        from ritmelli.ports.process import child as shown
        print(f"{sys.argv[1]} with {shown.__file__}; python {sys.version.split()[0]}, launcher {sys.executable}, interpreter {BASE}", flush=True)
        wrong = {"race": race, "fails": fails, "times": times}[sys.argv[1]]()
        print(f"{sys.argv[1]}: {wrong or 'as the card says'}", flush=True)
        sys.exit(1 if wrong else 0)
