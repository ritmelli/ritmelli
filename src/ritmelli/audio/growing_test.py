from io import DEFAULT_BUFFER_SIZE
from pathlib import Path
from threading import Condition, Event, Thread

import pytest

from ritmelli.audio import growing
from ritmelli.audio.feeder_test import Tape
from ritmelli.audio.feeder_wave_test import read
from ritmelli.audio.growing import Growing
from ritmelli.audio.waveform_test import noise


def test_a_reader_waits_at_the_current_end_and_drains_the_last_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting, done = Event(), Event()

    changed = Condition()
    wait = changed.wait

    def at_end() -> bool:
        waiting.set()
        return wait()

    monkeypatch.setattr(changed, "wait", at_end)
    monkeypatch.setattr(growing, "Condition", lambda: changed)
    file = tmp_path / "audio.webm"
    first = b"a" * DEFAULT_BUFFER_SIZE
    file.write_bytes(first + b"b")
    stream = Growing(str(file))
    blocks: list[bytes] = []

    def collect() -> None:
        blocks.extend(stream.blocks(Event()))
        done.set()

    Thread(target=collect, daemon=True).start()
    assert waiting.wait(1)
    assert blocks == [first, b"b"]
    with file.open("ab") as writer:
        writer.write(b"c")
    stream.notify(True)
    assert done.wait(1) and blocks == [first, b"b", b"c"]


def test_a_failed_transfer_stays_failed_when_another_reader_stops(
    tmp_path: Path,
) -> None:
    file = tmp_path / "audio.webm"
    file.write_bytes(b"partial")
    stream = Growing(str(file))
    stopped = Event()
    stream.notify(False)
    stopped.set()
    stream.notify()
    assert not list(stream.blocks(stopped))
    with pytest.raises(OSError, match="the download failed during playback"):
        next(stream.blocks(Event()))


def test_a_growing_file_keeps_its_waveform_like_a_remote_stream() -> None:
    stream = Growing("partial.webm")
    waves = read([(stream, 0.0, Tape(noise(0.04, 1), None))], 4)
    assert waves.get(stream) is not None
