from collections.abc import Generator
from io import DEFAULT_BUFFER_SIZE
from math import inf
from pathlib import Path
from threading import Condition, Event
from time import monotonic


class Growing(str):
    """A private file whose end is temporary until the source child answers."""

    def __init__(self, _path: str) -> None:
        self._changed = Condition()
        self._finished: bool | None = None
        self._closed = -inf
        self._readers: list[Event] = []

    def notify(self, finished: bool | None = None) -> None:
        with self._changed:
            if finished is not None:
                self._finished = finished
            self._changed.notify_all()

    @property
    def finished(self) -> bool:
        with self._changed:
            return self._finished is True

    @property
    def last_read(self) -> float:
        with self._changed:
            return monotonic() if self._readers else self._closed

    def blocks(self, stopped: Event) -> Generator[bytes]:
        self._readers.append(stopped)
        try:
            yield from self._blocks(stopped)
        finally:
            with self._changed:
                self._closed = monotonic()
                self._readers.remove(stopped)

    def _blocks(self, stopped: Event) -> Generator[bytes]:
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
