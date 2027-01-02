import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from weakref import WeakValueDictionary

import numpy as np
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.feeder import Decoder, OpenDecoder
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import CHANNELS, RATE
from ritmelli.ports.ffmpeg.tuning import EXIT_S, FREEZE_S, MEASURE_S, WAVE_RATE
from ritmelli.ports.process.child import (
    Child,
    limit_of,
    spawn,
    spawn_below_normal,
    spawn_below_normal_with_stderr,
)

FRAME_BYTES = CHANNELS * np.dtype(np.float32).itemsize
INTEGRATED = re.compile(rb"I:\s+(-?[\d.]+) LUFS")
DURATION = re.compile(rb"^  Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", re.MULTILINE)
GATE_LUFS = -70.0
REFUSED = re.compile(rb"\xf8(\d{3})")


class FfmpegFailed(RuntimeError):
    expected = True

    def __init__(self, code: int | None) -> None:
        super().__init__(f"ffmpeg did not exit with code 0: {code}")
        self.returncode = code


def coded(code: int | None) -> dict[str, float]:
    """The exit code as numbers. ffmpeg keeps in it the HTTP code of a stream refused
    with 400, 401, 403, 404 or 429, and of no other. Linux gives only the last byte of
    an exit code, and no HTTP code."""
    if code is None:
        return {}
    refused = REFUSED.fullmatch((-code & 0xFFFFFFFF).to_bytes(4, "little"))
    http = {"http": int(refused[1])} if refused else {}
    return {"exit": code, **http}


def exit_of(child: Child, good: tuple[int, ...], **numbers: float) -> int | None:
    """The exit code of an ffmpeg whose output ended. It tells a code that is not good
    and an end at a time limit, EXIT_S included, but no end that the app asked for."""
    cause = child.cause
    code = child.wait(EXIT_S)
    if code is None:
        cause = cause or "late"
    limit = limit_of(cause)
    if cause != "app" and (limit or code not in good):
        seconds = time.monotonic() - child.born
        numbers |= coded(code) | limit
        diagnostics.child("ffmpeg", opens=False, seconds=seconds, **numbers)
    return code


def over_http(stream: str) -> bool:
    return stream.startswith("http")


def network(stream: str) -> list[str]:
    if not over_http(stream):
        return []
    return [
        "-reconnect",
        "1",
        "-reconnect_streamed",
        "1",
        "-reconnect_delay_max",
        "4",
        "-reconnect_max_retries",
        "1",
        "-rw_timeout",
        str(int(FREEZE_S * 1e6)),
    ]


def command(ffmpeg: Path, stream: str, seconds: float) -> list[str]:
    seek = ["-ss", str(seconds)]
    if isinstance(stream, Growing):
        source = ["-protocol_whitelist", "pipe", "-xerror", "-i", "pipe:0"]
        if seconds:
            trim = f"aresample={RATE},atrim=start_sample={round(seconds * RATE)}"
            source.extend(["-af", trim])
    else:
        source = [*network(stream), *seek, "-i", stream]
    return [
        str(ffmpeg),
        "-nostdin",
        "-v",
        "error",
        *source,
        "-f",
        "f32le",
        "-ac",
        str(CHANNELS),
        "-ar",
        str(RATE),
        "-",
    ]


class FfmpegDecoder:
    """It counts the frames it gave only up to RATE: enough to tell whether there was
    sound, and too few to tell how long a track is."""

    _streaming = False

    def __init__(self, child: Child, **measure: float) -> None:
        self._child = child
        self._measure = measure
        self._frames = 0
        self._closing = threading.Lock()

    def read(self, frames: int) -> NDArray[np.float32] | None:
        raw = self._child.stdout.read(frames * FRAME_BYTES)
        raw = raw[: len(raw) - len(raw) % FRAME_BYTES]
        if raw:
            whole = len(raw) // FRAME_BYTES
            self._frames = min(self._frames + whole, RATE)
            return np.frombuffer(raw, np.float32).reshape(whole, CHANNELS)
        code = exit_of(
            self._child,
            (0,) if self._frames else (),
            frames=self._frames,
            streaming=self._streaming,
            **self._measure,
        )
        if code == 0:
            return None
        raise FfmpegFailed(code)

    def close(self) -> None:
        with self._closing:
            self._child.kill()
            self._child.wait(EXIT_S)


class StreamDecoder(FfmpegDecoder):
    _streaming = True
    _first = True

    def read(self, frames: int) -> NDArray[np.float32] | None:
        if not self._first:
            return super().read(frames)
        self._first = False
        timeout = threading.Timer(FREEZE_S, self._child.kill, ["frozen"])
        timeout.start()
        try:
            return super().read(frames)
        finally:
            timeout.cancel()


class ProgressiveDecoder(StreamDecoder):
    def __init__(self, child: Child, stream: Growing) -> None:
        super().__init__(child)
        self._stream = stream
        self._stopped = threading.Event()
        self._writer = threading.Thread(target=self._copy, daemon=True)
        self._writer.start()

    def _copy(self) -> None:
        try:
            for data in self._stream.blocks(self._stopped):
                try:
                    self._child.write(data)
                except OSError:
                    self._child.kill("gone")
                    return
        except OSError:
            self._child.kill()
        finally:
            self._child.close()

    def close(self) -> None:
        super().close()
        self._stopped.set()
        self._stream.notify()
        self._writer.join()


def decoder(ffmpeg: Path) -> OpenDecoder:
    def open_decoder(stream: str, seconds: float) -> Decoder:
        child = spawn(command(ffmpeg, stream, seconds))
        if isinstance(stream, Growing):
            return ProgressiveDecoder(child, stream)
        if over_http(stream):
            return StreamDecoder(child)
        return FfmpegDecoder(child)

    return open_decoder


def duration_of(ffmpeg: Path, stream: str, limit: float) -> float | None:
    argv = [str(ffmpeg), "-nostdin", "-hide_banner", *network(stream), "-i", stream]
    child = spawn_below_normal_with_stderr(argv, limit)
    found = DURATION.search(child.stdout.read())
    if found is None:
        exit_of(child, (1,), streaming=True, measures_duration=1)
        return None
    hours, minutes, seconds = map(float, found.groups())
    return hours * 3600 + minutes * 60 + seconds


def waveform_decoder(ffmpeg: Path) -> Callable[[str], Decoder]:
    def open_waveform(stream: str) -> Decoder:
        head = [str(ffmpeg), "-nostdin", "-v", "error", "-i", stream, "-vn"]
        tail = ["-f", "f32le", "-ac", str(CHANNELS), "-ar", str(int(WAVE_RATE)), "-"]
        return FfmpegDecoder(spawn_below_normal([*head, *tail]), draws_waveform=1)

    return open_waveform


class FileLoudness:
    def __init__(self, ffmpeg: Path) -> None:
        self._ffmpeg = ffmpeg
        self._lock = threading.Lock()
        self._children = WeakValueDictionary[threading.Event, Child]()
        self._stopped = False

    def measure(
        self, stream: str, done: Callable[[float | None], None]
    ) -> Callable[[], None]:
        """What it returns cancels this measure, and no other, from now on: also before
        its ffmpeg opens."""
        cancelled = threading.Event()
        threading.Thread(
            target=lambda: done(self._lufs(stream, cancelled)), daemon=True
        ).start()
        return lambda: self._cancel(cancelled)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            for child in self._children.values():
                child.kill()
                child.wait(EXIT_S)

    def _cancel(self, cancelled: threading.Event) -> None:
        with self._lock:
            cancelled.set()
            if (child := self._children.get(cancelled)) is not None:
                child.kill()

    def _lufs(self, stream: str, cancelled: threading.Event) -> float | None:
        head = [str(self._ffmpeg), "-nostdin", "-nostats", "-hide_banner", "-i", stream]
        tail = ["-vn", "-ac", str(CHANNELS), "-ar", str(RATE), "-af"]
        argv = [*head, *tail, "ebur128=framelog=quiet", "-f", "null", "-"]
        with self._lock:
            if self._stopped or cancelled.is_set():
                return None
            try:
                child = spawn_below_normal_with_stderr(argv, MEASURE_S)
            except OSError:
                return None
            self._children[cancelled] = child
        found = INTEGRATED.findall(child.stdout.read())
        good = (0,) if found else ()
        exit_of(child, good, streaming=False, measures_loudness=1)
        if not found or float(found[-1]) <= GATE_LUFS:
            return None
        return float(found[-1])
