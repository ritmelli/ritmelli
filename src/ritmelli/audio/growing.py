from collections.abc import Callable, Generator, Iterator
from io import DEFAULT_BUFFER_SIZE
from pathlib import Path
from threading import Condition, Event


class Temporary(str):
    failed = False


class Growing(Temporary):
    """A private file whose end is temporary until the source child answers."""

    def __init__(self, _path: str) -> None:
        self._changed = Condition()
        self._finished: bool | None = None
        self._readers = 0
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

    def discard(self, cleanup: Callable[[], None]) -> None:
        with self._changed:
            if self._readers:
                self._cleanup = cleanup
            else:
                cleanup()

    def blocks(self, stopped: Event) -> Generator[bytes]:
        with self._changed:
            self._readers += 1
        try:
            yield from self._blocks(stopped)
        finally:
            with self._changed:
                self._readers -= 1
                if not self._readers and self._cleanup:
                    cleanup, self._cleanup = self._cleanup, None
                    cleanup()

    def _blocks(self, stopped: Event) -> Iterator[bytes]:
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
