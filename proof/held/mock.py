from ritmelli.kernel import Emit, runs
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesChecked,
    DevicesFailed,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

DEFAULT = "Mock device"


@runs(OpenDevices, rail="devices")
def open_devices(effect: OpenDevices, emit: Emit, /) -> None:
    mic, headphones = effect.mic, effect.headphones
    if mic.endswith(":broken") or (headphones or "").endswith(":broken"):
        emit(DevicesFailed(effect, "mock device broken"))
    else:
        emit(
            DevicesOpened(
                effect,
                DEFAULT if mic == "default" else mic,
                DEFAULT if headphones == "default" else headphones,
            )
        )


@runs(RunMicSetup, rail="devices")
def run_mic_setup(effect: RunMicSetup, emit: Emit, /) -> None:
    emit(MicSetupEnded(effect, None))


@runs(CheckDevices, rail="devices")
def check_devices(effect: CheckDevices, emit: Emit, /) -> None:
    emit(DevicesChecked(effect, ()))
