from ritmelli.features.devices.state import DevicesState

CABLE = "cable"


def first_physical(*names: str | None) -> str | None:
    listed = (name for name in names if name is not None)
    return next((name for name in listed if CABLE not in name.lower()), None)


def default_mic(devices: DevicesState, /) -> str | None:
    return first_physical(devices.default_input, *filter(None, devices.inputs))
