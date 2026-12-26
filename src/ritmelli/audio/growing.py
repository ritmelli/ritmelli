from collections.abc import Iterator
from io import DEFAULT_BUFFER_SIZE
from pathlib import Path
from threading import Condition, Event


class Growing(str):
    """A private file whose end is temporary until the source child answers."""

    def __init__(self, _path: str) -> None:
        self._changed = Condition()
        self._finished: bool | None = None

    def notify(self, finished: bool | None = None) -> None:
        with self._changed:
            if finished is not None:
                self._finished = finished
            self._changed.notify_all()

    @property
    def finished(self) -> bool:
        with self._changed:
            return self._finished is True

    def blocks(self, stopped: Event) -> Iterator[bytes]:
        with Path(self).open("rb") as file:
            while True:
                with self._changed:
                    if stopped.is_set():
                        return
                    if self._finished is False:
                        raise OSError("the download failed during playback")
                    data = file.read(DEFAULT_BUFFER_SIZE)
                    if not data:
                        if self._finished:
                            return
                        self._changed.wait()
                        continue
                yield data


def streaming(stream: str) -> bool:
    return isinstance(stream, Growing) or stream.startswith("http")


def complete(stream: str) -> bool:
    return stream.finished if isinstance(stream, Growing) else not streaming(stream)
