import contextlib
import math
from collections.abc import Callable
from threading import Event
from time import monotonic
from typing import Any

from ritmelli.ports.sound_device.tuning import HEADPHONES_AGAIN_S


class Headphones:
    """The stream of the headphones, which opens again with the microphone open."""

    def __init__(
        self, name: str, made: Callable[..., Any], forget_queued: Callable[[], None]
    ) -> None:
        self.name = name
        self._made, self._forget_queued = made, forget_queued
        self._stream = contextlib.ExitStack()
        self._tried_at = -math.inf
        self._ended = self._open()

    def _open(self) -> Event:
        self._stream.close()
        ended = Event()
        with contextlib.ExitStack() as opening:
            stream = self._made(finished_callback=ended.set)
            opening.push(stream)
            self._forget_queued()
            stream.start()
            self._stream = opening.pop_all()
        return ended

    def open_again(self, listed: tuple[str, ...]) -> None:
        if self.name not in listed or not self._ended.is_set():
            return
        if (now := monotonic()) - self._tried_at >= HEADPHONES_AGAIN_S:
            self._tried_at = now
            self._ended = self._open()

    def close(self) -> None:
        self._stream.close()
