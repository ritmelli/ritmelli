import json
import os
import threading
import time

from ritmelli import diagnostics
from ritmelli.kernel import Emit, runs
from ritmelli.machine.installed import MIC_MODE, MIC_TASK
from ritmelli.machine.mic_check import CHECK_MAX_S, recorded
from ritmelli.machine.mic_setup import devices_of
from ritmelli.machine.tasks import run_to_end
from ritmelli.ports.process.child import app_argv
from ritmelli.ports.process.run import run
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesChecked,
    DevicesFailed,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)
from ritmelli.ports.sound_device.start import reopen, report_filter, started

_one_task_run = threading.Lock()
PLANT = os.environ.get("PROOF_OPEN", "").split()


@runs(OpenDevices, rail="devices")
def open_devices(effect: OpenDevices, emit: Emit, /) -> None:
    if PLANT and effect.lane == "devices.choose_mic":
        PLANT.clear()
        time.sleep(40)
    if not started():
        raise RuntimeError("the sound is not started")
    try:
        opened, target = reopen(effect.mic, effect.headphones)
    except Exception as error:
        diagnostics.fault(error, "open_devices")
        emit(DevicesFailed(effect, str(error)))
    else:
        emit(DevicesOpened(effect, opened.mic, opened.headphones))
        report_filter(emit, opened.mic, target)


@runs(RunMicSetup, rail="devices")
def run_mic_setup(effect: RunMicSetup, emit: Emit, /) -> None:
    def setup() -> None:
        with _one_task_run:
            error = run_to_end(MIC_TASK)
        if error is not None:
            print(f"mic setup: {error!a}")
        emit(MicSetupEnded(effect, error))

    threading.Thread(target=setup, daemon=True).start()


def _check_apart(effect: CheckDevices, names: list[str], emit: Emit) -> None:
    named = [f"--aparelho={name}" for name in names]
    try:
        _, out = run(app_argv(MIC_MODE, "confere", *named), CHECK_MAX_S)
        found = json.loads(out.splitlines()[-1])["silent"]
        silent = tuple(devices_of(found))
    except Exception as error:
        diagnostics.fault(error, "check_devices")
        print(f"devices: not checked ({error!a})")
    else:
        if silent:
            print(f"devices: silent: {'; '.join(silent)!a}")
        emit(DevicesChecked(effect, silent))


@runs(CheckDevices, rail="devices")
def check_devices(effect: CheckDevices, emit: Emit, /) -> None:
    names: list[str] = []
    if effect.only_recorded:
        names = recorded()
        print(f"devices: {len(names)} recorded silent")
        if not names:
            return
    apart = threading.Thread(target=_check_apart, args=(effect, names, emit))
    apart.daemon = True
    apart.start()
