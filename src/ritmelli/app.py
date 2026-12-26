"""The entry point of ritmelli.exe. The first argument picks a mode from MODES.

With no argument the exe runs the app, as --run does, since that is what the Start
menu shortcut and the end of the setup run.
A first argument that is not in MODES exits with 2 at once. The uninstaller waits
for each line an old setup left in its log, so an argument this exe does not know
must never open the app.
"""

import contextlib
import faulthandler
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
RAISED = 70
LOG_MAX = 1 << 20


def version() -> str:
    """The version the build gave, from the file the recipe puts next to this script."""
    return Path(__file__).with_name("version.txt").read_text(encoding="ascii")


def describe(args: Sequence[str]) -> int:
    """Writes what this exe is to the file in args: the exe has no console. The
    modules are those of the package inside the exe, found by folder as the kernel
    will find its commands. A build that froze only what app.py imports lists fewer,
    and build_info.py refuses it."""
    from ritmelli.machine.build import build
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
    built = build()
    described = {
        "version": version(),
        "commit": built.commit if built else None,
        "modes": sorted(MODES),
        "modules": sorted(module.name for module in found),
        "updater": updater,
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
    Failed, both SYSTEM tasks go, and only a full setup makes them again. An error
    outside the round, such as a log that does not open, goes in the state, and the exe
    still fails."""
    from ritmelli.machine import processes, protected_folder, tasks, update_hook
    from ritmelli.update import client, run_state

    if reason := protected_folder.unprotected_reason():
        errors = tasks.disarm(UPDATE_TASK)
        print(f"the app folder isn't protected: {reason}", *errors, sep="\n")
        return 1
    folder = Path(sys.executable).with_name("atualizacao")
    try:
        folder.mkdir(exist_ok=True)
        log = folder / "atualizador.log"
        with contextlib.suppress(OSError):
            if log.stat().st_size > LOG_MAX:
                log.replace(log.with_name("atualizador.anterior.log"))
        config = client.Config(version(), folder, *update_hook.read())
        with log.open("a", encoding="utf-8") as out, contextlib.redirect_stdout(out):
            client.run_round(config, processes)
    except Exception as error:
        run_state.write(folder, client.failure(error))
        raise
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


def _link(args: Sequence[str]) -> int:
    from ritmelli.transports.unopened import recorded

    with recorded():
        from ritmelli.transports import link

    return link.main(args)


def _run(args: Sequence[str]) -> int:
    from ritmelli.transports.unopened import recorded

    with recorded():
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
    "--link": _link,
    "--mock": _mock,
    "--run": _run,
    "--source": _source,
    "--voice-changer": _voice_changer,
    "--analyze": _analyze,
    UPDATE_MODE: update,
    MIC_MODE: _mic_setup,
}
CHILD_MODES = ("--source", "--voice-changer", "--analyze")
UNATTENDED_MODES = {*CHILD_MODES, UPDATE_MODE, MIC_MODE}


def _tell_on_stderr() -> None:
    """A child writes there each fault, and its Python stack if native code crashes."""
    from ritmelli import diagnostics

    diagnostics.to_stderr()
    if sys.stderr is not None:
        faulthandler.enable()


def _unattended(name: str, args: Sequence[str]) -> int:
    """The exe opens a dialog for an exception nobody caught, and ends only once someone
    closes it. The app waits on a child, and no one sees the dialog of a SYSTEM task, so
    both end with an exit code instead. A child tells the fault too. A SYSTEM task has
    no destination for it: the update round keeps it in its state, and the mic setup
    does not."""
    if name in CHILD_MODES:
        _tell_on_stderr()
    try:
        return MODES[name](args)
    except Exception as error:
        from ritmelli import diagnostics

        diagnostics.fault(error, name.removeprefix("--"))
        return RAISED


def main(argv: Sequence[str]) -> int:
    if not argv:
        return _run([])
    if argv[0] in UNATTENDED_MODES:
        return _unattended(argv[0], argv[1:])
    mode = MODES.get(argv[0])
    return UNKNOWN if mode is None else mode(argv[1:])


if __name__ == "__main__":
    from ritmelli import proof_plants as proof_plants

    sys.exit(main(sys.argv[1:]))
