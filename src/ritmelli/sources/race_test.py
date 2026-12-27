"""Throwaway: a child opened through the launcher of a virtual environment, put in its job late, suspended or not."""
import ctypes, os, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from queue import Empty, SimpleQueue

import pytest

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CHILD = """
import subprocess, sys, tempfile
print("up", flush=True)
for line in sys.stdin:
    program = line.strip()
    argv = [sys.executable, "-c", "import time; time.sleep(60)"] if program == "python" else [program, "--headless=new", "--no-first-run", "--remote-debugging-port=0", "--user-data-dir=" + tempfile.mkdtemp(), "about:blank"]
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


def under(pid, found):
    tree = {pid}
    while more := {each for each, (parent, _) in found.items() if parent in tree and each not in tree}: tree |= more
    return tree - {pid}


def set_up(way, late, seen):
    """way: suspended, as the draft, or running, as the head. late: the job waits for the interpreter, for 3 s at most."""
    from ritmelli.ports.process import child
    if way == "running": child.CREATE_SUSPENDED = 0
    real = child.windows_job
    def job(pid):
        end = time.monotonic() + 3
        while late and time.monotonic() < end:
            if any(name == "python.exe" for name in [listed()[each][1] for each in under(pid, listed()) if each in listed()]): seen.append("interpreter up before the job"); break
            time.sleep(0.01)
        return real(pid)
    child.windows_job = job
    return child


def app(way, late, program):
    seen, heard = [], SimpleQueue()
    child = set_up(way, late == "late", seen)
    made = child.open_child([sys.argv[5], "-c", CHILD], heard.put, lambda line: print("said", line, flush=True), None)
    heard.get(timeout=20); made.send(program); heard.get(timeout=20)
    print("ready", made.pid, type(made.target).__name__, seen or "no interpreter before the job", flush=True)
    if sys.stdin.readline() == "kill\n": made.kill()
    time.sleep(30)


def case(way, late, program, ending):
    opened = subprocess.Popen([BASE, "-u", __file__, "app", way, late, program, sys.executable], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=os.environ | {"PYTHONPATH": os.pathsep.join([str(Path(__file__).parents[2]), *(each for each in sys.path[1:] if each)])})
    line = opened.stdout.readline(); tree = set()
    try:
        if not line.startswith("ready"): opened.kill(); return f"NOT READY {line} {opened.stdout.read()[-900:]}"
        time.sleep(1.5); before = listed(); tree = under(int(line.split()[1]), before)
        ran = sorted(before[each][1] for each in tree)
        if ending == "kill": opened.stdin.write("kill\n"); opened.stdin.flush()
        else: opened.kill()
        time.sleep(3); now = listed()
        left = sorted(now[each][1] for each in tree if now.get(each) == before[each])
        return f"target {line.split()[2]}, {line.split(maxsplit=3)[3].strip()}; launcher over {len(ran)}: {ran[:4]}; left 3 s after: {left or 'nothing'}"
    finally:
        opened.kill()
        for each in tree: subprocess.run(["taskkill", "/F", "/PID", str(each)], capture_output=True)


def times(way, python):
    from ritmelli.ports.process import child
    suspended, child.CREATE_SUSPENDED = child.CREATE_SUSPENDED, 0x4 if way == "suspended" else 0
    real, opens, first = child.let_go, [], []
    if way == "running": child.let_go = lambda _: None
    for _ in range(30):
        heard = SimpleQueue(); began = time.perf_counter()
        made = child.open_child([python, "-c", "print(1, flush=True); import sys; sys.stdin.read()"], heard.put, lambda _: None, None)
        opens.append(time.perf_counter() - began); heard.get(timeout=10); first.append(time.perf_counter() - began); made.kill(); made.wait(5)
    child.CREATE_SUSPENDED, child.let_go = suspended, real
    return f"open {statistics.median(opens) * 1000:.1f} ms (max {max(opens) * 1000:.1f}), first line {statistics.median(first) * 1000:.0f} ms"


def fails(what):
    from ritmelli.ports.process import child
    kept, heard, before = (child.windows_job, child.let_go), SimpleQueue(), set(under(os.getpid(), listed()))
    def boom(_): raise RuntimeError("between the two steps")
    def stuck(_): raise OSError("the child could not be let go")
    if what == "refused": child.windows_job = lambda _: None
    if what == "between": child.windows_job = boom
    if what == "stuck": child.let_go = stuck
    try:
        made = child.open_child([sys.executable, "-c", CHILD], heard.put, lambda _: None, None)
        said = f"opened, target {type(made.target).__name__}, said {heard.get(timeout=10)}"; made.kill(); made.wait(5)
    except Exception as error: said = f"raised {type(error).__name__}: {error}"
    finally: child.windows_job, child.let_go = kept
    time.sleep(0.5); left = [listed()[each][1] for each in under(os.getpid(), listed()) - before if each in listed()]
    return f"{said}; processes left {left or 'none'}"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.timeout(400)
def test_race(capfd):
    from concurrent.futures import ThreadPoolExecutor
    cases = [(way, late, program, ending) for way in ("running", "suspended") for late in ("late", "now") for program in ("python", EDGE) for ending in ("kill", "app killed")]
    with capfd.disabled():
        print("\nRACE python", sys.version.split()[0], sys.executable, "| base", BASE, flush=True)
        with ThreadPoolExecutor(3) as pool:
            for each, said in zip(cases, pool.map(lambda each: case(*each), cases)): print("RACE", each[0], each[1], Path(each[2]).name, each[3], "|", said, flush=True)
        for what in ("refused", "between", "stuck"): print("RACE fails", what, "|", fails(what), flush=True)
        for name, python in (("launcher", sys.executable), ("interpreter", BASE)):
            for way in ("running", "suspended", "running", "suspended"): print("RACE time", name, way, "|", times(way, python), flush=True)


if __name__ == "__main__" and sys.argv[1] == "app": app(*sys.argv[2:5])
