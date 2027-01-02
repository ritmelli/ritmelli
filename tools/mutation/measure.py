"""measure.py <cases> <workers,...>, in the checkout of a commit. MUTATE is the folder of mutate.py.
It makes the cases of mutate.py, takes some of them evenly, and runs them with 1, 2... at once."""
import ast, json, os, re, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import SimpleQueue

sys.path.insert(0, os.environ["MUTATE"])
import mutate

WINDOWS = sys.platform == "win32"
FAILED = re.compile(rb"(?m)^(?:FAILED|ERROR) (\S+)")


def cpu():
    if WINDOWS:
        import ctypes
        idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, (idle, kernel, user)))
        return (kernel.value + user.value - idle.value) / 1e7
    import resource
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def timed(run):
    wall, used = time.monotonic(), cpu()
    done = run()
    return done, round(time.monotonic() - wall, 2), round(cpu() - used, 2)


def say(**row):
    print(json.dumps({"at": NAME, **row}), flush=True)


def ordered(root, copy, path):
    folders = [root / folder for folder in Path(path).parents]
    if mutate.catalog_covers(root, path):
        folders.append(root / mutate.CONFORMANCE)
    names = mutate.collected(root)
    tests = [t for f in folders for t in sorted({p for n in names for p in f.glob(n)})]
    tests = [copy / t.relative_to(root) for t in tests]
    if mutate.failure(copy, tests) is not None:
        return None
    imports = re.compile(rf"(?m)^(from|import) .*\b{Path(path).stem}\b")
    first = sorted(tests, key=lambda t: not imports.search(t.read_text("utf-8")))
    if first != tests and mutate.failure(copy, first) is None:
        tests = first
    return [t.relative_to(copy) for t in tests]


def cases(root, path, lines, equivalent):
    source = (root / path).read_bytes()
    for function, parent, field, node in mutate.sites(ast.parse(source), "<module>"):
        made = [*mutate.removals(parent, field, node), *mutate.swaps(node),
                *mutate.entries(field, node, lines), *mutate.calls(parent, field, node),
                *mutate.subpatterns(node), *mutate.parts(parent, node)]
        for new in map(ast.unparse, made):
            change = f"{ast.unparse(node)} -> {new}"
            if lines & set(range(node.lineno, node.end_lineno + 1)) and (path, function, change) not in equivalent:
                yield path, source, mutate.mutant(source, node, new)


def main(root, most, widths):
    central = mutate.equivalents(root / "tools/mutation/equivalent.toml")
    made, order, alone = [], {}, [0.0, 0.0]
    with tempfile.TemporaryDirectory() as folder:
        copy, wall, _ = timed(lambda: mutate.copied(root, Path(folder)))
        say(copy_wall=wall, cores=os.cpu_count())
        for path, lines in mutate.changed(root, "HEAD^1").items():
            listed = central | mutate.equivalents(root / Path(path).parent / "equivalent.toml")
            mine = list(cases(root, path, lines, listed))
            order[path], wall, used = timed(lambda: ordered(root, copy, path))
            alone = [alone[0] + wall, alone[1] + used]
            made += mine if order[path] else []
            if not order[path]:
                say(fails_with_no_change=path)
    named = {}
    step = max(1, len(made) / most)
    taken = [made[int(i * step)] for i in range(min(most, len(made)))]
    say(files=len(order), cases=len(made), taken=len(taken), alone_wall=round(alone[0], 1), alone_cpu=round(alone[1], 1))
    for width in widths:
        with tempfile.TemporaryDirectory() as folder:
            free = SimpleQueue()
            for i in range(width):
                free.put(mutate.copied(root, Path(folder) / str(i)))

            def one(case):
                path, source, new = case
                copy = free.get()
                start = time.monotonic()
                (copy / path).write_bytes(new)
                output = mutate.failure(copy, [copy / t for t in order[path]])
                (copy / path).write_bytes(source)
                free.put(copy)
                if found := FAILED.search(output or b""):
                    named[case] = found[1].decode()
                late = output is not None and (b"Timeout" in output or b"ran past" in output)
                return output is not None, late, round(time.monotonic() - start, 2)

            with ThreadPoolExecutor(width) as pool:
                done, wall, used = timed(lambda: list(pool.map(one, taken)))
        say(width=width, wall=wall, cpu=used, caught="".join("01"[c] for c, _, _ in done),
            late="".join("01"[l] for _, l, _ in done), each=[s for *_, s in done])

    with tempfile.TemporaryDirectory() as folder:
        copy = mutate.copied(root, Path(folder))

        def only(case):
            path, source, new = case
            (copy / path).write_bytes(new)
            output = mutate.failure(copy, [named[case]])
            (copy / path).write_bytes(source)
            return output is not None

        done, wall, used = timed(lambda: [only(case) for case in taken if case in named])
        say(only_the_failed_test=len(done), wall=wall, cpu=used, caught=sum(done))


if __name__ == "__main__":
    NAME = sys.argv[3]
    main(Path.cwd(), int(sys.argv[1]), [*map(int, sys.argv[2].split(","))])
