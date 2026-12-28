from collections.abc import Callable, Generator
from io import DEFAULT_BUFFER_SIZE
from math import inf
from pathlib import Path
from threading import Condition, Event
from time import monotonic


class Temporary(str):
    failed = False
    partial: "Growing | None" = None


class Growing(Temporary):
    """A private file whose end is temporary until the source child answers."""

    def __init__(self, _path: str) -> None:
        self._changed = Condition()
        self._finished: bool | None = None
        self._closed = -inf
        self._readers: list[Event] = []
        self._cleanup: Callable[[], None] | None = None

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

    def discard(self, cleanup: Callable[[], None]) -> None:
        with self._changed:
            if self._readers:
                self._cleanup = cleanup
            else:
                cleanup()

    def blocks(self, stopped: Event) -> Generator[bytes]:
        with self._changed:
            self._readers.append(stopped)
        try:
            yield from self._blocks(stopped)
        finally:
            with self._changed:
                self._closed = monotonic()
                self._readers.remove(stopped)
                if not self._readers and self._cleanup:
                    cleanup, self._cleanup = self._cleanup, None
                    cleanup()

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
