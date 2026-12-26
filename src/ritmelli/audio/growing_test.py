from collections.abc import Generator
from io import DEFAULT_BUFFER_SIZE
from pathlib import Path
from threading import Condition, Event, Thread
from typing import cast

import pytest

from ritmelli.audio import growing
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Tape, feeding, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.waveform import Waveforms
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
    assert blocks == [first, b"b"] and stream.has_reader
    with file.open("ab") as writer:
        writer.write(b"c")
    stream.notify(True)
    assert done.wait(1) and blocks == [first, b"b", b"c"]
    assert not stream.has_reader


def test_a_failed_transfer_stays_failed_when_another_reader_stops(
    tmp_path: Path,
) -> None:
    file = tmp_path / "audio.webm"
    file.write_bytes(b"partial")
    stream = Growing(str(file))
    stopped = Event()
    gone, closed, failed = (stream.blocks(each) for each in (stopped, Event(), Event()))
    assert [next(gone), next(closed), next(failed)] == [b"partial"] * 3
    stream.notify(False)
    stopped.set()
    stream.notify()
    assert not list(gone) and not list(stream.blocks(stopped))
    assert stream.has_reader
    with pytest.raises(OSError, match="the download failed during playback"):
        next(failed)
    with pytest.raises(OSError, match="the download failed during playback"):
        next(stream.blocks(Event()))
    assert stream.has_reader
    cast(Generator[bytes], closed).close()
    assert not stream.has_reader


def test_a_growing_file_keeps_its_waveform_and_loudness_like_a_remote_stream() -> None:
    stream = Growing("partial.webm")
    deck, waves, tape = Deck(150), Waveforms(), Tape(noise(1.0, 1), None)
    measures: dict[str, tuple[float, bool]] = {}
    feeder = Feeder(deck, opener(tape), 150, 150, measures, waves)
    with feeding(feeder):
        deck.switch(1, 0.0)
        feeder.ask(Feed(1, stream, 0.0, True, False, "youtube:a"))
        assert tape.closed.wait(1)
    assert waves.get("youtube:a") is not None
    assert measures["youtube:a"][1]


def test_a_failed_transfer_keeps_the_audio_already_buffered_without_looping() -> None:
    deck = Deck(4)
    tape = Tape(music(1.0), RuntimeError("exit code 1"))
    feeder = Feeder(deck, opener(tape), 4, 4, {})
    with feeding(feeder):
        deck.switch(1, 0.0)
        feeder.ask(Feed(1, Growing("partial.webm"), 0.0, False, True))
        assert tape.closed.wait(1)
    assert [value(deck), value(deck)] == [1.0, None]
    assert deck.failed == "exit code 1" and not deck.ended
