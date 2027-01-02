import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import uuid
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
from functools import partial
from http.client import HTTPConnection
from pathlib import Path
from typing import IO, Any, cast

from forked import Forked, import_once

START_TIMEOUT = 10.0
READ_TIMEOUT = 10.0
STOP_TIMEOUT = 2.0
SETTLE = 2.0
SCRIPTS = "src/ritmelli/features"
OPENED = ("pc", "phone", "remote")
STEP_ROLES = (*OPENED, "public")
STEP_KEYS = {"role", "command", "args", "reply", "state"}
AT_ONCE = 8
STDERR = 2
TRACEBACK = b"Traceback (most recent call last)"
MOCK = [sys.executable, "-m", "ritmelli.app", "--mock"]

type App = subprocess.Popen[bytes] | Forked
type Start = Callable[[list[str]], App]


def _shown(line: str) -> str:
    sys.stdout.write(f"{line}\n")
    sys.stdout.flush()
    return line


def _connection(url: str) -> HTTPConnection:
    return HTTPConnection(url.removeprefix("http://"), timeout=READ_TIMEOUT)


def _ports(app: App) -> dict[str, str]:
    lines: queue.Queue[bytes] = queue.Queue()
    out = cast(IO[bytes], app.stdout)
    threading.Thread(target=lambda: lines.put(out.readline())).start()
    try:
        line = lines.get(timeout=START_TIMEOUT)
    except queue.Empty:
        raise TimeoutError(f"the app printed no ports in {START_TIMEOUT} s") from None
    if not line:
        raise EOFError("the app exited before it printed its ports")
    return json.loads(line)


def _stopped(app: App) -> str:
    cast(IO[bytes], app.stdin).close()
    try:
        code = app.wait(STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        app.kill()
        app.wait()
        return f"the app did not exit in {STOP_TIMEOUT} s"
    return f"the app exited with {code}" if code else ""


def _relayed(errors: IO[bytes]) -> int:
    tracebacks = 0
    for line in errors:
        os.write(STDERR, line)
        tracebacks += line.startswith(TRACEBACK)
    return tracebacks


def _opened(command: list[str], args: list[str]) -> App:
    pipe = subprocess.PIPE
    return subprocess.Popen([*command, *args], stdin=pipe, stdout=pipe, stderr=pipe)


@contextmanager
def _running(
    start: Start, args: list[str], lines: list[str], where: str
) -> Generator[tuple[App, dict[str, str]]]:
    app = start(args)
    with ThreadPoolExecutor() as relay:
        told = relay.submit(_relayed, cast(IO[bytes], app.stderr))
        try:
            yield app, _ports(app)
        finally:
            _stopped(app)
            for _ in range(told.result()):
                lines.append(_shown(f"FAIL {where}: the app logged a traceback"))


def _sent(ports: dict[str, str], role: str, name: str, args: object) -> tuple[int, Any]:
    remote = role == "remote"
    door = _connection(ports["pc" if remote else role])
    headers = {"X-Ritmelli-Remote": ports["remote"], "X-Ritmelli-Id": uuid.uuid4().hex}
    body = json.dumps(args)
    door.request("POST", f"/api/command/{name}", body, headers if remote else {})
    reply = door.getresponse()
    raw = reply.read()
    try:
        return reply.status, json.loads(raw)
    except ValueError:
        return reply.status, {"text": raw.decode()}


def _mismatches(want: dict[str, Any], seen: dict[str, Any]) -> list[str]:
    wrong: list[str] = []
    for path, each in want.items():
        feature, _, field = path.partition(".")
        got = seen.get(feature, {}).get(field)
        if not _matches(each, got):
            wrong.append(f"{path} {json.dumps(got)} does not match {json.dumps(each)}")
    return wrong


def _state(pc: str, want: dict[str, Any]) -> list[str]:
    deadline = time.monotonic() + SETTLE
    events = HTTPConnection(pc.removeprefix("http://"), timeout=SETTLE)
    events.request("GET", "/api/events")
    sock = events.sock
    lines = iter(events.getresponse())
    wrong, before = ["no state"], b""
    with suppress(StopIteration, TimeoutError):
        while wrong and (left := deadline - time.monotonic()) > 0:
            sock.settimeout(left)
            line = next(lines)
            if before == b"event: state\n":
                seen = json.loads(line.removeprefix(b"data: "))["state"]
                wrong = _mismatches(want, seen)
            before = line
    return wrong


def _matches(want: Any, got: Any) -> bool:
    if isinstance(want, dict):
        pairs = cast(dict[str, Any], want).items()
        return isinstance(got, dict) and all(
            key in got and _matches(each, got[key]) for key, each in pairs
        )
    if isinstance(want, list):
        wanted, seen = cast(list[Any], want), cast(list[Any], got)
        same = isinstance(got, list) and len(seen) == len(wanted)
        return same and all(map(_matches, wanted, seen))
    return want == got


def _command(ports: dict[str, str], name: str, about: dict[str, Any]) -> Iterator[str]:
    def asked(role: str, args: object, wanted: tuple[int, ...], what: str) -> str:
        line = f"{name} {what} as {role}"
        try:
            status, said = _sent(ports, role, name, args)
        except OSError as error:
            raise OSError(f"{line}: {error}") from error
        if status in wanted:
            return f"PASS {line}"
        return f"FAIL {line}: {status} {json.dumps(said)}"

    roles = [role for role in OPENED if role in about["roles"]]
    outside = [role for role in OPENED if role not in about["roles"]]
    if not about["filled"]:
        yield from (asked(role, {}, (501,), "shell answers 501") for role in roles[:1])
        return
    example = about["example"]
    yield from (asked(role, example, (200, 409), "example") for role in roles)
    yield from (asked(role, example, (403,), "refused") for role in outside[:1])


def _every_command(start: Start) -> list[str]:
    lines: list[str] = []
    try:
        with _running(start, [], lines, "every command") as (app, ports):
            door = _connection(ports["pc"])
            door.request("GET", "/api/contract")
            commands = json.loads(door.getresponse().read())["commands"]
            for name, about in commands.items():
                lines += map(_shown, _command(ports, name, about))
            if wrong := _stopped(app):
                raise RuntimeError(wrong)
    except Exception as error:
        lines.append(_shown(f"FAIL every command: {error}"))
    return lines


def _step(ports: dict[str, str], step: dict[str, Any]) -> list[str]:
    wrong = [f"{key} is not a key of a step" for key in sorted(step.keys() - STEP_KEYS)]
    if "role" in step and step["role"] not in STEP_ROLES:
        if "command" in step:
            raise KeyError(step["role"])
        return [*wrong, f"{step['role']!r} is not a role of a step"]
    if "command" in step or "reply" in step:
        status, said = _sent(ports, step["role"], step["command"], step["args"])
        got = {**said, "status": status}
        if not _matches(step.get("reply", {}), got):
            reply = json.dumps(step["reply"])
            wrong.append(f"the reply {json.dumps(got)} does not match {reply}")
    if "state" in step:
        wrong += _state(ports["pc"], step["state"])
    return wrong


def _restarts(step: dict[str, Any]) -> bool:
    return step.keys() == {"restart"} and step["restart"] is True


def _script(start: Start, script: Path) -> list[str]:
    lines: list[str] = []
    where = script.name
    try:
        played = tomllib.loads(script.read_text("utf-8"))
        with tempfile.TemporaryDirectory() as folder, ExitStack() as apps:
            seed = Path(folder, "seed.json")
            seed.write_text(json.dumps(played.get("seed", {})), "utf-8")
            restarting = any(map(_restarts, played.get("step", [])))
            data = ["--data", str(Path(folder, "data"))] if restarting else []
            first = _running(start, ["--seed", str(seed), *data], lines, script.name)
            child, ports = apps.enter_context(first)
            for number, step in enumerate(played["step"], 1):
                where = f"{script.name} step {number}"
                if _restarts(step):
                    wrong = _stopped(child)
                    again = _running(start, data, lines, script.name)
                    child, ports = apps.enter_context(again)
                elif "restart" in step:
                    wrong = "restart is a step of its own: restart = true"
                else:
                    wrong = "; ".join(_step(ports, step))
                lines.append(
                    _shown(f"FAIL {where}: {wrong}" if wrong else f"PASS {where}")
                )
    except Exception as error:
        lines.append(_shown(f"FAIL {where}: {error}"))
    return lines


def main(argv: list[str]) -> int:
    folder = SCRIPTS
    if argv[:1] == ["--scripts"]:
        folder, argv = argv[1], argv[2:]
    by_command = partial(_opened, argv or MOCK)
    start: Start = by_command
    if not argv and sys.platform == "linux":
        import_once()
        start = Forked
    scripts = sorted(Path(folder).glob("*/*.proof.toml"))
    missing = [] if Path(folder).is_dir() else [_shown(f"FAIL {folder}: not a folder")]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        checks = [pool.submit(_every_command, by_command)]
        checks += [pool.submit(_script, start, script) for script in scripts]
        lines = missing + [line for check in checks for line in check.result()]
    return 1 if any(line.startswith("FAIL") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
