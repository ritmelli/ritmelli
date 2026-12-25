import argparse
import contextlib
import json
import os
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.machine import filter_dll, mic_check, mic_slots, protected_folder, tasks
from ritmelli.machine.build import build
from ritmelli.machine.installed import MIC_ACTIONS, MIC_MODE, MIC_TASK

RESULT = "result.json"


class Failed(Exception):
    """Its cause, if any, is the error of the first microphone to refuse the filter."""

    def __init__(self, error: str, report: mic_check.Report | None = None) -> None:
        super().__init__(error)
        self.report = report


def _device_of(name: str) -> str:
    if not name.endswith(")"):
        return name
    depth = 0
    for i in range(len(name) - 1, 0, -1):
        depth += {")": 1, "(": -1}.get(name[i], 0)
        if depth == 0:
            return name[i + 1 : -1]
    return name


def devices_of(names: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(map(_device_of, names)))


def _folder() -> Path:
    return Path(sys.executable).with_name("microfone")


def _put_on_all(refused: list[OSError]) -> mic_check.Report | None:
    """The error of each microphone the filter did not go on goes in refused, which the
    caller still has when the audio service does not come back and this raises."""
    dll = Path(sys.executable).parent / "_internal" / "microfone" / "micfx.dll"
    replaced = filter_dll.place(str(dll), str(_folder()))
    changed = False
    failures: list[str] = []
    for endpoint, name, device in mic_slots.microphones():
        try:
            with contextlib.suppress(mic_slots.LeftOut):
                changed |= mic_slots.put_on(endpoint)
        except OSError as error:
            refused.append(error)
            failures.append(
                f"the filter wasn't installed on {name} ({device}): {error}"
            )
    if changed or replaced:
        if restart_error := filter_dll.restart(only_service=not changed):
            failures.append(restart_error)
    report = mic_check.after_restart() if changed or replaced else None
    if failures:
        first = next(iter(refused), None)
        raise Failed("; ".join(failures), report) from first
    return report


def _save_result(result: Record) -> None:
    """How the last mic setup went, for the app to read. The caller checks the protected
    folder first. A result that cannot be saved does not stop the mic setup."""
    with contextlib.suppress(Exception):
        built = build()
        version = built.version if built else None
        _folder().mkdir(exist_ok=True)
        _write(str(_folder() / RESULT), {"version": version, **result})


def _outcome(
    report: mic_check.Report | None,
    error: BaseException | None = None,
    microphones: int = 0,
) -> Record:
    silent = report.silent if report else None
    outcome: Record = {
        "ended": True,
        "ok": error is None,
        "failed_microphones": microphones,
        "silent_devices": None if silent is None else len(devices_of(silent)),
        "faults": report.faults if report else (),
    }
    if error is not None:
        outcome["fault"] = diagnostics.described(error, "mic_setup")
    return outcome


def _install(task: bool, by_task: bool) -> mic_check.Report | None:
    """Saves the result twice, with no name of a device: as the mic setup starts, so
    that one killed halfway leaves a trace, and as it ends."""
    if reason := protected_folder.unprotected_reason():
        errors = "; ".join(tasks.disarm(MIC_TASK)) or "the SYSTEM tasks were removed"
        raise Failed(f"the app folder isn't protected ({reason}): {errors}")
    begun: Record = {"at": datetime.now(UTC).isoformat(), "by_task": by_task}
    _save_result(begun | {"ended": False})
    refused: list[OSError] = []
    try:
        if task:
            code, out = tasks.create(MIC_TASK, tasks.MIC_XML, sys.executable)
            if code:
                raise Failed(f"couldn't create the task ({code}): {out.strip()}")
        report = _put_on_all(refused)
    except Failed as failed:
        cause = failed.__cause__ or failed
        _save_result(begun | _outcome(failed.report, cause, len(refused)))
        raise
    except Exception as error:
        _save_result(begun | _outcome(None, error, len(refused)))
        raise
    _save_result(begun | _outcome(report))
    return report


def _forget(folder: Path, protected: bool) -> None:
    if protected:
        shutil.rmtree(folder, ignore_errors=True)
    tasks.delete(MIC_TASK)
    mic_slots.forget_hosts()
    filter_dll.forget()
    mic_check.record([])


def _remove() -> None:
    changed = False
    for endpoint, _, _ in mic_slots.microphones():
        changed |= mic_slots.give_back(endpoint)
    left = any(mic_slots.has_filter(mic[0]) for mic in mic_slots.microphones())
    reason = protected_folder.unprotected_reason()
    folder = _folder()
    if not left:
        mic_slots.remove_com()
    try:
        error = filter_dll.restart(only_service=False) if changed else None
    finally:
        if not left:
            _forget(folder, protected=not reason)
    if reason:
        restored = f"the microphones were restored, and {folder} was left as it is"
        raise Failed(f"the app folder isn't protected ({reason}): {restored}")
    if error:
        raise Failed(error)


def _write(path: str, result: dict[str, object]) -> None:
    partial = Path(f"{path}.partial")
    try:
        partial.write_text(json.dumps(result), encoding="ascii")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def _change(action: str, task: bool, result_file: str | None) -> int:
    install, _ = MIC_ACTIONS
    result: dict[str, object] = {"ok": True}
    report = None
    try:
        report = _install(task, result_file is None) if action == install else _remove()
    except Failed as failed:
        result = {"ok": False, "erro": str(failed)}
        report = failed.report
    except Exception as error:
        result = {"ok": False, "erro": f"{type(error).__name__}: {error}"}
    if report is not None:
        result["conferencia"] = report.summary
        result["aparelhos"] = devices_of(report.silent or ())
    code = 1
    try:
        if result_file:
            _write(result_file, result)
        code = 0 if result["ok"] else 1
    finally:
        if report is not None and report.stuck:
            os._exit(code)
    return code


def main(args: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog=MIC_MODE)
    parser.add_argument("action", choices=(*MIC_ACTIONS, "estado", "confere"))
    parser.add_argument("--tarefa", action="store_true")
    parser.add_argument("--saida")
    parser.add_argument("--aparelho", action="append")
    options = parser.parse_args(args)
    if options.action == "confere":
        print(json.dumps(mic_check.run(options.aparelho)))
    elif options.action == "estado":
        for endpoint, name, device in mic_slots.microphones(active_only=True):
            mark = "filter" if mic_slots.has_filter(endpoint) else "no filter"
            print(f"{name} ({device}) {endpoint}: {mark}")
    elif not getattr(sys, "frozen", False):
        print("the mic setup only runs in the installed executable")
    else:
        return _change(options.action, options.tarefa, options.saida)
    return 0
