from ritmelli.features.devices.state import DevicesState


def left(devices: DevicesState, mic: str, /) -> bool:
    """Whether the last list tells that the microphone is gone. A list with no device
    tells nothing, one with no name can be this microphone, and Windows gives the
    default after the inputs, so the default can be one that has just come."""
    listed = bool(devices.inputs or devices.outputs)
    known = (*devices.inputs, devices.default_input)
    return listed and mic not in known and "" not in known
