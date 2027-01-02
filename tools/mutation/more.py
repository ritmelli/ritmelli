"""more.py beside <path> <runs> <width>: the tests of a file with no change, side by side: each failure is a false one.
more.py again <cases> <label>: each case alone, and then only the test that failed, alone."""
import json, os, re, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import SimpleQueue

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure
from measure import mutate, timed

measure.NAME = " ".join(sys.argv[1:])
FAILED = re.compile(rb"(?m)^(?:FAILED|ERROR) (\S+)")


def beside(root, path, runs, width):
    with tempfile.TemporaryDirectory() as folder:
        free = SimpleQueue()
        copies = [mutate.copied(root, Path(folder) / str(i)) for i in range(width)]
        order, wall, used = timed(lambda: measure.ordered(root, copies[0], path))
        measure.say(alone_wall=wall, alone_cpu=used, ok=bool(order), tests=len(order or []))
        if not order:
            return
        for copy in copies:
            free.put(copy)

        def one(_):
            copy = free.get()
            output = mutate.failure(copy, [copy / t for t in order])
            free.put(copy)
            return None if output is None else (FAILED.findall(output)[:1] or [output[-200:]])[0].decode("utf-8", "replace")

        with ThreadPoolExecutor(width) as pool:
            done, wall, used = timed(lambda: list(pool.map(one, range(runs))))
        measure.say(runs=runs, beside=width, wall=wall, cpu=used, false_failures=[d for d in done if d])


def again(root, most):
    made, order = [], {}
    with tempfile.TemporaryDirectory() as folder:
        copy = mutate.copied(root, Path(folder))
        for path, lines in mutate.changed(root, "HEAD^1").items():
            mine = list(measure.cases(root, path, lines, set()))
            order[path] = measure.ordered(root, copy, path) if mine else []
            made += mine if order[path] else []
        step = max(1, len(made) / most)
        whole, only, unnamed = [0.0, 0.0], [0.0, 0.0], 0
        for path, source, new in [made[int(i * step)] for i in range(min(most, len(made)))]:
            (copy / path).write_bytes(new)
            output, wall, used = timed(lambda: mutate.failure(copy, [copy / t for t in order[path]]))
            whole = [whole[0] + wall, whole[1] + used]
            named = FAILED.search(output or b"")
            if named:
                test = named[1].decode()
                _, wall, used = timed(lambda: mutate.failure(copy, [test]))
                only = [only[0] + wall, only[1] + used]
            unnamed += not named
            (copy / path).write_bytes(source)
        measure.say(cases=min(most, len(made)), whole=[round(x, 1) for x in whole], only_the_failed_test=[round(x, 1) for x in only], unnamed=unnamed)


if __name__ == "__main__":
    if sys.argv[1] == "beside":
        beside(Path.cwd(), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    else:
        again(Path.cwd(), int(sys.argv[2]))
