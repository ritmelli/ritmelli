import traceback
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.ports.sound_device.tuning import MODEL_THREADS


def open_downbeat(path: Path | None) -> Downbeat | None:
    if path is None:
        return None
    try:
        from ritmelli.ports.onnx.session import on_cpu

        session = on_cpu(path, int(MODEL_THREADS))
    except Exception as error:
        diagnostics.fault(error, "downbeat")
        traceback.print_exc()
        return None
    return None if session is None else Downbeat(session.run)
