import io
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple
from unittest.mock import Mock

import numpy as np
import pytest

from ritmelli.audio.feeder import Decoder
from ritmelli.audio.messages import BLOCK
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.ports.ffmpeg import run
from ritmelli.ports.process import child as process

FFMPEG = Path("bin", "ffmpeg.exe")
FORBIDDEN = 3436169992
WRITE = """
import array, sys
frames, tail, code = map(int, sys.argv[1:])
sys.stdout.buffer.write(array.array("f", range(frames * 2)).tobytes() + bytes(tail))
sys.exit(code)
"""
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows processes")


class Opened(NamedTuple):
    argv: list[list[str]]
    children: list[process.Child]
    waits: list[float]
    kills: list[int]


def fake_ffmpeg(
    monkeypatch: pytest.MonkeyPatch, frames: int, tail: int, code: int
) -> Opened:
    opened = Opened([], [], [], [])
    wait = process.Child.wait
    terminate = process.terminate

    def spawn(argv: Sequence[str]) -> process.Child:
        opened.argv.append(list(argv))
        fake = [sys.executable, "-c", WRITE, str(frames), str(tail), str(code)]
        opened.children.append(process.spawn(fake))
        return opened.children[-1]

    def waited(child: process.Child, timeout: float) -> int | None:
        opened.waits.append(timeout)
        return wait(child, timeout)

    def killed(pid: int) -> None:
        opened.kills.append(pid)
        terminate(pid)

    monkeypatch.setattr(run, "spawn", spawn)
    monkeypatch.setattr(process.Child, "wait", waited)
    monkeypatch.setattr(process, "terminate", killed)
    return opened


def exited(
    said: bytes, code: int | None, cause: process.Cause | None = None
) -> process.Child:
    """An ffmpeg that wrote said and ended with code, killed for cause."""
    opened = Mock(stdout=io.BytesIO(said))
    opened.poll.return_value = code
    child = process.Child(opened)
    child.cause = cause
    return child


def told(recorded: Told) -> list[Record]:
    """What was told since the last call, but for the times."""
    records = [*recorded]
    recorded.clear()
    for each in records:
        del each["at"], each["up"], each["numbers"]["seconds"]
    return records


def of_ffmpeg(**numbers: float) -> Record:
    ended = {"kind": "child", "process": "ffmpeg", "opens": False}
    return {**ended, "numbers": numbers}


def written(blocks: int) -> list[list[list[float]]]:
    return (
        np.arange(blocks * BLOCK * 2, dtype=np.float32).reshape(-1, BLOCK, 2).tolist()
    )


def reads(decoder: Decoder, count: int) -> list[object]:
    blocks = [decoder.read(BLOCK) for _ in range(count)]
    return [None if block is None else block.tolist() for block in blocks]


def test_a_stream_reconnects_once_and_a_file_takes_no_network_option() -> None:
    head = [str(FFMPEG), "-nostdin", "-v", "error"]
    tail = ["-f", "f32le", "-ac", "2", "-ar", "48000", "-"]
    network = [
        "-reconnect",
        "1",
        "-reconnect_streamed",
        "1",
        "-reconnect_delay_max",
        "4",
        "-reconnect_max_retries",
        "1",
        "-rw_timeout",
        "5000000",
    ]
    stream = "https://example.com/a"
    file = [*head, "-ss", "10.0", "-i", "a.webm", *tail]
    assert run.command(FFMPEG, "a.webm", 10.0) == file
    assert run.command(FFMPEG, stream, 0.0) == [
        *head,
        *network,
        "-ss",
        "0.0",
        "-i",
        stream,
        *tail,
    ]


@pytest.mark.timeout(10)
@on_windows
def test_three_blocks_come_whole_then_none_once_ffmpeg_exits_with_0(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = fake_ffmpeg(monkeypatch, 3 * BLOCK, 0, 0)
    decoder = run.decoder(FFMPEG)("a.webm", 10.0)
    assert reads(decoder, 4) == [*written(3), None]
    assert opened.argv == [run.command(FFMPEG, "a.webm", 10.0)]


@pytest.mark.timeout(5)
@on_windows
def test_a_tail_short_of_a_frame_is_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ffmpeg(monkeypatch, 2 * BLOCK, 5, 0)
    decoder = run.decoder(FFMPEG)("a.webm", 0.0)
    assert reads(decoder, 3) == [*written(2), None]


@pytest.mark.timeout(10)
@on_windows
def test_an_exit_code_other_than_0_raises_after_the_audio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_ffmpeg(monkeypatch, BLOCK, 0, 1)
    decoder = run.decoder(FFMPEG)("a.webm", 0.0)
    assert reads(decoder, 1) == written(1)
    with pytest.raises(RuntimeError, match=r"did not exit with code 0: 1$"):
        decoder.read(BLOCK)


@pytest.mark.timeout(5)
@on_windows
def test_close_kills_the_child_and_a_second_close_meanwhile_kills_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = fake_ffmpeg(monkeypatch, 1000 * BLOCK, 0, 0)
    decoder = run.decoder(FFMPEG)("a.webm", 0.0)
    killed = process.terminate
    second = threading.Thread(target=decoder.close)

    def close_meanwhile(pid: int) -> None:
        monkeypatch.setattr(process, "terminate", killed)
        second.start()
        second.join(0.2)
        killed(pid)

    monkeypatch.setattr(process, "terminate", close_meanwhile)
    decoder.close()
    second.join()
    [child] = opened.children
    assert (opened.kills, opened.waits) == ([child.pid], [1.0, 1.0])
    assert child.wait(0) == 1


def test_a_waveform_decodes_the_whole_file_at_12_khz_below_normal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[list[str]] = []
    monkeypatch.setattr(run, "spawn_below_normal", opened.append)
    run.waveform_decoder(FFMPEG)("a.webm")
    head = [str(FFMPEG), "-nostdin", "-v", "error", "-i", "a.webm", "-vn"]
    assert opened == [[*head, "-f", "f32le", "-ac", "2", "-ar", "12000", "-"]]
