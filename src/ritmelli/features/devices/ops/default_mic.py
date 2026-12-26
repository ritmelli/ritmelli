from ritmelli.features.devices.state import DevicesState

CABLE = "cable"


def first_physical(*names: str | None) -> str | None:
    return next((name for name in names if name and CABLE not in name.lower()), None)


def default_mic(devices: DevicesState, /) -> str | None:
    return first_physical(devices.default_input, *devices.inputs)
