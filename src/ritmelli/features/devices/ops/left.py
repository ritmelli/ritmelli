from ritmelli.features.devices.state import DevicesState


def left(devices: DevicesState, mic: str, /) -> bool:
    """Whether the last list tells that the microphone is gone. A list with no device is
    the sound of Windows starting again, and one with no name can be this microphone."""
    listed = bool(devices.inputs or devices.outputs)
    return listed and mic not in devices.inputs and "" not in devices.inputs
