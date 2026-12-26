from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices

DEFAULT = "default"


def is_one_of(name: str | None, /, *names: str | None) -> bool:
    return (name and name.lower()) in [each and each.lower() for each in names]


def wanted(state: State, /) -> OpenDevices:
    devices = state[DevicesState]
    connected = devices.inputs + devices.outputs
    mic = devices.chosen_mic
    if connected and not is_one_of(mic, *devices.inputs):
        mic = DEFAULT
    headphones = devices.chosen_headphones or None
    if headphones and connected and not is_one_of(headphones, *devices.outputs):
        headphones = DEFAULT
    return OpenDevices(mic, headphones)


def _opened_by_a_part(
    said: str, opened: str | None, listed: tuple[str, ...], /
) -> str | None:
    whole = is_one_of(said, DEFAULT, "", *listed)
    here = opened if is_one_of(opened, *listed) else None
    return here if here and not whole and said.lower() in here.lower() else None


def wanted_after_choice(state: State, /) -> OpenDevices:
    devices, asked = state[DevicesState], wanted(state)
    mic = _opened_by_a_part(devices.chosen_mic, devices.active_mic, devices.inputs)
    headphones = _opened_by_a_part(
        devices.chosen_headphones, devices.active_headphones, devices.outputs
    )
    return OpenDevices(mic or asked.mic, headphones or asked.headphones)
