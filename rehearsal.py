"""A rehearsal that is never merged: each scenario of FOLDER, ROUNDS times.

Each file runs in a process of its own. A scenario past its timeout writes down where it
stopped and ends that process, and another one goes on with the rest of the file."""

import asyncio
import gc
import json
import linecache
import os
import reprlib
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent
FOLDER = "src/ritmelli/ports/session"
ROUNDS = int(os.environ.get("REHEARSAL_ROUNDS", "5"))
WORKERS = int(os.environ.get("REHEARSAL_WORKERS", "2"))
WHOLE_S = 460.0
FIRST = ("child", "link", "relay", "local_app", "relink")
ASKED = "child_test.py child_refused_test.py link_probe_test.py wait_probe_test.py"
INTO = os.environ.get("REHEARSAL_INTO", "")
DONE = set(json.loads(os.environ.get("REHEARSAL_DONE", "[]")))
HUNG = 75
MARK = {"passed": "ok", "failed": "FAIL", "skipped": "skip", "hang": "HANG"}

short = reprlib.Repr()
short.maxstring = short.maxother = 160
short.maxlist = short.maxtuple = short.maxdict = short.maxset = 8


def tell(**what: Any) -> None:
    with open(INTO, "a", encoding="utf-8") as file:
        file.write(json.dumps(what) + "\n")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    items[:] = [each for each in items if each.nodeid not in DONE]
    tell(kind="collected", ids=[each.nodeid for each in items])


def pytest_runtest_logstart(nodeid: str) -> None:
    tell(kind="start", id=nodeid)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    captured = "".join(f"\n--- {name}\n{text}" for name, text in report.sections)
    probe = "_probe_" in report.nodeid and report.when == "call"
    tell(
        kind="report",
        id=report.nodeid,
        when=report.when,
        outcome=report.outcome,
        seconds=report.duration,
        text=report.longreprtext + captured if report.failed or probe else "",
    )


def pytest_timeout_set_timer(item: Any, settings: Any) -> bool:
    item.rehearsal = threading.Timer(settings.timeout, hung, [item, settings.timeout])
    item.rehearsal.daemon = True
    item.rehearsal.start()
    return True


def pytest_timeout_cancel_timer(item: Any) -> bool:
    item.rehearsal.cancel()
    return True


def shown(frame: Any) -> str:
    code, line = frame.f_code, frame.f_lineno
    text = linecache.getline(code.co_filename, line).strip()
    at = f"  {code.co_filename}:{line} in {code.co_qualname}\n      {text}"
    if FOLDER.replace("/", os.sep) in code.co_filename:
        for name, value in [*frame.f_locals.items()]:
            try:
                at += f"\n        {name} = {short.repr(value)}"
            except Exception as error:
                at += f"\n        {name}: {type(error).__name__}"
    return at


def awaited_by(waits: Any) -> Iterator[str]:
    """The frames of a task from the outside in, and what the last of them waits for."""
    for _ in range(60):
        if waits is None:
            return
        for kind in ("cr", "gi", "ag"):
            if hasattr(waits, f"{kind}_frame"):
                if frame := getattr(waits, f"{kind}_frame"):
                    yield shown(frame)
                inner = "gi_yieldfrom" if kind == "gi" else f"{kind}_await"
                waits = getattr(waits, inner)
                break
        else:
            if asyncio.isfuture(waits):
                yield f"  waits for {waits!r}"
                return
            within = [
                each
                for each in gc.get_referents(waits)
                if asyncio.isfuture(each)
                or any(hasattr(each, f"{kind}_frame") for kind in ("cr", "gi", "ag"))
            ]
            if not within:
                yield f"  waits for {waits!r}"
            waits = within[0] if within else None


def loops() -> Iterator[str]:
    tasks = [*getattr(asyncio.tasks, "_scheduled_tasks", ())]
    tasks += [*getattr(asyncio.tasks, "_eager_tasks", ())]
    by_loop = defaultdict[Any, list[Any]](list)
    for task in tasks:
        if not task.done():
            by_loop[task.get_loop()].append(task)
    for loop, own in by_loop.items():
        yield f"== loop {loop!r}, its time {loop.time()}, real {time.monotonic()}"
        yield f"  ready: {[*map(short.repr, loop._ready)]}"
        for timer in sorted(loop._scheduled)[:12]:
            yield f"  timer in {timer.when() - loop.time():.3f}: {short.repr(timer)}"
        if proactor := getattr(loop, "_proactor", None):
            for future, _, what, call in [*proactor._cache.values()]:
                name = getattr(call, "__qualname__", call)
                yield f"  overlapped: {future!r} on {what!r} by {name}"
        for task in own:
            yield f"== task {task.get_name()} {task!r}"
            yield from awaited_by(task.get_coro())


def transports() -> Iterator[str]:
    kept = (
        "_paused _closing _conn_lost _eof _eof_written _empty_waiter _read_fut"
        " _write_fut _pending_write _pending_data_length _protocol_paused"
        " _called_connection_lost"
    ).split()
    for each in gc.get_objects():
        if type(each).__name__ in (
            "_ProactorSocketTransport",
            "_SelectorSocketTransport",
        ):
            has = {name: getattr(each, name) for name in kept if hasattr(each, name)}
            buffer = getattr(each, "_buffer", None)
            flat = isinstance(buffer, bytearray | bytes)
            waiting = len(buffer) if flat else sum(map(len, buffer or ()))
            yield f"  {each!r} {each.get_extra_info('sockname')} -> " + (
                f"{each.get_extra_info('peername')} buffer={waiting} {has}"
            )


def of_pytest(frame: Any) -> bool:
    file = frame.f_code.co_filename
    return any(each in file for each in ("pytest", "pluggy", "<frozen"))


def hung(item: pytest.Item, limit: float) -> None:
    told: list[str] = []
    main = threading.main_thread().ident
    try:
        names = {each.ident: each.name for each in threading.enumerate()}
        for ident, frame in sys._current_frames().items():
            if ident != threading.get_ident():
                told.append(f"== thread {names.get(ident)}")
                stack = [each for each, _ in traceback.walk_stack(frame)][::-1]
                told += [shown(each) for each in stack if not of_pytest(each)]
        for part in (loops, transports):
            try:
                told += part()
            except Exception:
                told.append(f"{part.__name__}: {traceback.format_exc()}")
        tops = Counter[str]()
        for _ in range(20):
            frame = sys._current_frames()[main or 0]
            tops[f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno}"] += 1
            time.sleep(0.05)
        told.append(f"== the main thread over 1 s: {tops.most_common(6)}")
        capture: Any = item.config.pluginmanager.getplugin("capturemanager")
        capture.suspend_global_capture(item)
        told += [f"== captured\n{each}" for each in capture.read_global_capture()]
        logged = item.stash.get(caplog_records(), {})
        told += [f"== log {each.getMessage()}" for own in logged.values() for each in own]
    except Exception:
        told.append(traceback.format_exc())
    finally:
        tell(kind="hang", id=item.nodeid, seconds=limit, text="\n".join(told))
        os._exit(HUNG)


def caplog_records() -> Any:
    from _pytest.logging import caplog_records_key

    return caplog_records_key


class Rehearsal:
    def __init__(self) -> None:
        self.began, self.lock = time.monotonic(), threading.Lock()
        self.results = defaultdict[str, dict[int, str]](dict)

    def left(self) -> float:
        return WHOLE_S - (time.monotonic() - self.began)

    def say(self, text: str) -> None:
        with self.lock:
            print(text, flush=True)

    def once(self, file: str, round_: int, done: set[str], folder: Path) -> bool:
        """Runs what is left of a file. Gives whether some of it is left still."""
        into = folder / f"{Path(file).stem}-{round_}-{len(done)}.jsonl"
        into.touch()
        told = {"REHEARSAL_INTO": str(into), "REHEARSAL_DONE": json.dumps([*done])}
        argv = [sys.executable, "-m", "pytest", file, "-p", "no:cacheprovider"]
        argv += ["--tb=short", "--showlocals", "-q"]
        with (out := into.with_suffix(".out")).open("wb") as output:
            process = subprocess.Popen(
                argv,
                cwd=ROOT,
                env=os.environ | told,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            try:
                process.wait(max(self.left(), 1))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        records = [json.loads(line) for line in into.read_text("utf-8").splitlines()]
        collected = {i for r in records if r["kind"] == "collected" for i in r["ids"]}
        ended = self.kept(records, round_)
        if process.returncode not in (0, 1, HUNG) or not collected:
            said = out.read_text("utf-8", "replace")[-6000:]
            self.say(f"!! {file} round {round_}: exit {process.returncode}\n{said}")
        done |= ended
        return bool(ended) and bool(collected - done)

    def kept(self, records: list[dict[str, Any]], round_: int) -> set[str]:
        seconds, outcome = Counter[str](), dict[str, str]()
        ended = set[str]()
        for each in records:
            if each["kind"] not in ("report", "hang"):
                continue
            id_ = each["id"]
            seconds[id_] += each["seconds"]
            how = each.get("outcome", "hang")
            if outcome.get(id_, "passed") == "passed":
                outcome[id_] = how
            if how == "hang" or each["when"] == "teardown":
                ended.add(id_)
            if each["text"]:
                name = f"{MARK[how]} round {round_} {id_.rpartition('/')[2]}"
                self.say(f"::group::{name}\n{each['text']}\n::endgroup::")
        for id_ in ended:
            result = f"{MARK[outcome[id_]]} {seconds[id_]:.2f}"
            self.results[id_][round_] = result
            self.say(f"round {round_}: {result} s {id_.rpartition('/')[2]}")
        return ended

    def file(self, file: str, round_: int, folder: Path) -> None:
        done = set[str]()
        while self.left() > 5 and self.once(file, round_, done, folder):
            pass

    def run(self) -> int:
        asked = os.environ.get("REHEARSAL_FILES", ASKED).split()
        found = sorted(each.name for each in (ROOT / FOLDER).glob("*_test.py"))
        files = [each for each in found if not asked or each in asked]
        files.sort(key=lambda each: not each.startswith(FIRST))
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
            ThreadPoolExecutor(WORKERS) as pool,
        ):
            for round_ in range(1, ROUNDS + 1):
                for each in files:
                    pool.submit(self.file, f"{FOLDER}/{each}", round_, Path(folder))
        print(f"\n== the {ROUNDS} rounds, in {time.monotonic() - self.began:.0f} s")
        fell = 0
        for id_, rounds in sorted(self.results.items()):
            each = [rounds.get(n, "not run") for n in range(1, ROUNDS + 1)]
            bad = sum(not text.startswith(("ok", "skip")) for text in each)
            fell += bool(bad)
            print(f"{ROUNDS - bad}/{ROUNDS} | {' | '.join(each)} | {id_[len(FOLDER) + 1:]}")
        print(f"== {len(self.results)} scenarios, {fell} did not pass every round")
        return 1 if fell else 0


def pytest_cmdline_main() -> int | None:
    if INTO:
        return None
    reconfigure: Any = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(errors="backslashreplace")
    return Rehearsal().run()
