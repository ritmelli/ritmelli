import contextlib
import math
from collections.abc import Callable
from threading import Event
from time import monotonic
from typing import Any

from ritmelli.ports.sound_device.tuning import HEADPHONES_AGAIN_S


class Headphones:
    """The stream of the headphones, which opens again with the microphone open."""

    def __init__(self, made: Callable[..., Any], forget_queued: Callable[[], None]):
        self._made, self._forget_queued = made, forget_queued
        self._stream = contextlib.ExitStack()
        self._ended = Event()
        self._tried_at = -math.inf

    def open(self) -> None:
        self._stream.close()
        self._forget_queued()
        ended = Event()
        self._stream.enter_context(self._made(finished_callback=ended.set))
        self._ended = ended

    def open_again(self) -> None:
        now = monotonic()
        if self._ended.is_set() and now - self._tried_at >= HEADPHONES_AGAIN_S:
            self._tried_at = now
            self.open()

    def close(self) -> None:
        self._stream.close()
