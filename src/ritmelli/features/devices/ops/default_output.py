from ritmelli.features.devices.state import DevicesState


def default_output(devices: DevicesState, /) -> str | None:
    listed = devices.default_output in devices.outputs
    return devices.default_output if listed else None
