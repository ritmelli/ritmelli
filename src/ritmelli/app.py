"""The entry point of ritmelli.exe. The first argument picks a mode from MODES.

With no argument the exe runs the app, as --run does, since that is what the Start
menu shortcut and the end of the setup run.
A first argument that is not in MODES exits with 2 at once. The uninstaller waits
for each line an old setup left in its log, so an argument this exe does not know
must never open the app.
"""

import contextlib
import json
import pkgutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import ritmelli
from ritmelli.machine.installed import (
    MIC_MODE,
    UPDATE_ACTIONS,
    UPDATE_MODE,
    UPDATE_TASK,
)

UNKNOWN = 2
LOG_MAX = 1 << 20


def version() -> str:
    """The version the build gave, from the file the recipe puts next to this script."""
    return Path(__file__).with_name("version.txt").read_text(encoding="ascii")


def _raised_here(work: Callable[[], object]) -> dict[str, object]:
    import traceback

    from ritmelli.reports.trace import Trace

    try:
        work()
    except Exception as error:
        raw = traceback.extract_tb(error.__traceback__)[2:]
        frames: list[dict[str, object]] = []
        for at in raw:
            file = at.filename.replace("\\", "/")
            file = file.split("site-packages/")[-1].split("src/")[-1]
            ours = file.startswith("ritmelli/")
            file = file.removeprefix("ritmelli/")
            frame = {"file": file, "function": at.name, "line": at.lineno, "ours": ours}
            frames.append(frame)
        fault = {"type": type(error).__name__, "frames": frames, "causes": []}
        moved = fault | {"frames": [frame | {"line": 9999} for frame in frames]}
        return {
            "raised": repr(error),
            "raw": [f"{at.filename}:{at.lineno} {at.name}" for at in raw],
            "told": Trace.of(fault, "app", True),
            "told_with_the_line_9999": Trace.of(moved, "app", True),
        }
    raise AssertionError("it did not fail")


def _traces() -> list[dict[str, object]]:
    from aiohttp import web

    from ritmelli.features.pairing.pair import Pair
    from ritmelli.features.pairing.state import PairingState
    from ritmelli.kernel import State

    state = State().put(PairingState(code="\u00e9"))
    return [
        _raised_here(lambda: Pair("1").apply(state)),
        _raised_here(lambda: web.Response(body=b"a", text="b")),
    ]


def describe(args: Sequence[str]) -> int:
    """Writes what this exe is to the file in args: the exe has no console. The
    modules are those of the package inside the exe, found by folder as the kernel
    will find its commands. A build that froze only what app.py imports lists fewer,
    and build_info.py refuses it."""
    from ritmelli.update import keys, manifest

    if len(args) != 1:
        return UNKNOWN
    found = pkgutil.walk_packages(ritmelli.__path__, "ritmelli.")
    limits = {
        "manifest": manifest.MANIFEST_MAX,
        "signature": manifest.SIGNATURE_MAX,
        "setup": manifest.SETUP_MAX,
    }
    updater = {
        "manifest_url": keys.MANIFEST_URL,
        "keys": keys.KEYS,
        "apps": [manifest.APP],
        "limits": limits,
    }
    described = {
        "version": version(),
        "modes": sorted(MODES),
        "modules": sorted(module.name for module in found),
        "updater": updater,
        "frozen": getattr(sys, "frozen", False),
        "traces": _traces(),
    }
    Path(args[0]).write_text(json.dumps(described), encoding="utf-8")
    return 0


def update(args: Sequence[str]) -> int:
    """Alone, the round of the update task. The setup runs tarefa, which creates the
    task, and the uninstaller runs remove, which ends and deletes it."""
    from ritmelli.machine import tasks

    action = args[0] if args else None
    create, remove = UPDATE_ACTIONS
    if action == remove:
        tasks.delete(UPDATE_TASK, end=True)
        return 0
    if action not in (None, create):
        print(f"unknown mode: {action}")
        return UNKNOWN
    if not getattr(sys, "frozen", False):
        print("the update task and its round only run in the installed executable")
        return 0
    return _round() if action is None else _create_task()


def _round() -> int:
    """The round runs as SYSTEM the setup it downloads into the app folder, so the
    folder must pass the protected folder rule before anything is written there.
    Failed, both SYSTEM tasks go, and only a full setup makes them again."""
    from ritmelli.machine import processes, protected_folder, tasks, update_hook
    from ritmelli.update import client

    if reason := protected_folder.unprotected_reason():
        errors = tasks.disarm(UPDATE_TASK)
        print(f"the app folder isn't protected: {reason}", *errors, sep="\n")
        return 1
    folder = Path(sys.executable).with_name("atualizacao")
    folder.mkdir(exist_ok=True)
    log = folder / "atualizador.log"
    with contextlib.suppress(OSError):
        if log.stat().st_size > LOG_MAX:
            log.replace(log.with_name("atualizador.anterior.log"))
    config = client.Config(version(), folder, *update_hook.read())
    with log.open("a", encoding="utf-8") as out, contextlib.redirect_stdout(out):
        client.run_round(config, processes)
    return 0


def _create_task() -> int:
    from ritmelli.machine import protected_folder, tasks

    if reason := protected_folder.unprotected_reason():
        tasks.delete(UPDATE_TASK, end=True)
        print(f"no update task: the app folder isn't protected: {reason}")
        return 1
    code, out = tasks.create(UPDATE_TASK, tasks.UPDATE_XML, sys.executable)
    if code:
        print(f"couldn't create the update task ({code}): {out.strip()}")
    return code


def _contract(args: Sequence[str]) -> int:
    from ritmelli.transports import contract

    return contract.main(args)


def _mock(args: Sequence[str]) -> int:
    from ritmelli.transports import mock

    return mock.main(args)


def _run(args: Sequence[str]) -> int:
    from ritmelli.transports import run

    return run.main(args)


def _source(args: Sequence[str]) -> int:
    from ritmelli.sources import child

    return child.main(args)


def _voice_changer(args: Sequence[str]) -> int:
    from ritmelli.ports.voice_changer import child

    return child.main(args)


def _analyze(args: Sequence[str]) -> int:
    from ritmelli.ports.analysis import child

    return child.main(args)


def _mic_setup(args: Sequence[str]) -> int:
    from ritmelli.machine import mic_setup

    return mic_setup.main(args)


MODES: dict[str, Callable[[Sequence[str]], int]] = {
    "--describe": describe,
    "--contract": _contract,
    "--mock": _mock,
    "--run": _run,
    "--source": _source,
    "--voice-changer": _voice_changer,
    "--analyze": _analyze,
    UPDATE_MODE: update,
    MIC_MODE: _mic_setup,
}


def main(argv: Sequence[str]) -> int:
    if not argv:
        return _run([])
    mode = MODES.get(argv[0])
    return UNKNOWN if mode is None else mode(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
