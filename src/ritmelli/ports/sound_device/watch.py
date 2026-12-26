from collections.abc import Callable
from threading import Event, Thread

from ritmelli import diagnostics
from ritmelli.ports.sound_device.tuning import WATCH_S
from ritmelli.ports.win_volume.run import Devices


def watch(
    read: Callable[[], Devices],
    on_change: Callable[[Devices], None],
    on_same: Callable[[Devices], None],
) -> Callable[[], None]:
    stopped = Event()

    def look() -> None:
        seen = None
        while not stopped.wait(WATCH_S):
            try:
                devices = read()
                if devices == seen:
                    on_same(devices)
                else:
                    seen = devices
                    on_change(devices)
            except Exception as error:
                diagnostics.fault(error, "watch")

    thread = Thread(target=look, daemon=True)
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join()

    return stop
