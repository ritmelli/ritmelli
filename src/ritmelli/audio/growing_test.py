from io import DEFAULT_BUFFER_SIZE
from math import inf
from pathlib import Path
from threading import Condition, Event, Lock, Thread

import pytest

from ritmelli.audio import growing
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_repeat_test import Polled
from ritmelli.audio.feeder_test import Tape, feeding, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import Ended, Jump, Load
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound_reason_test import Records, named, reasons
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
    assert blocks == [first, b"b"]
    with file.open("ab") as writer:
        writer.write(b"c")
    stream.notify(True)
    assert done.wait(1) and blocks == [first, b"b", b"c"]


def test_a_failed_transfer_stays_failed_when_another_reader_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock, now = Lock(), 1.0

    def clock() -> float:
        assert lock.locked()
        return now

    monkeypatch.setattr(growing, "Condition", lambda: Condition(lock))
    monkeypatch.setattr(growing, "monotonic", clock)
    file = tmp_path / "audio.webm"
    file.write_bytes(b"partial")
    stream = Growing(str(file))
    assert stream.last_read == -inf
    stopped = Event()
    closed = stream.blocks(Event())
    assert next(closed) == b"partial"
    stream.notify(False)
    stopped.set()
    stream.notify()
    assert not list(stream.blocks(stopped))
    with pytest.raises(OSError, match="the download failed during playback"):
        next(stream.blocks(Event()))
    now = 2.0
    assert stream.last_read == now
    closed.close()
    now = 3.0
    assert stream.last_read == 2.0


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
    deck = Polled(4)
    deck.end(0, 1)
    deck.rewind()
    tape = Tape(music(1.0), RuntimeError("exit code 1"))
    feeder = Feeder(deck, opener(tape), 4, 4, {})
    with feeding(feeder):
        deck.switch(1, 0.0)
        feeder.ask(Feed(1, Growing("partial.webm"), 0.0, False, True))
        assert tape.closed.wait(1)
        assert deck.polls.get(timeout=1) and not deck.polls.get(timeout=1)
    assert [value(deck), value(deck)] == [1.0, None]
    assert deck.failed == "exit code 1" and not deck.ended


@pytest.mark.parametrize("error", [None, OSError()])
def test_a_seek_past_the_end_after_a_cut_still_reports_an_unready_track(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records, error: OSError | None
) -> None:
    told, feed = Told(), Feed(3, Growing("part"), 60, False, False, retry_before=165)
    polls, b = Polls(monkeypatch, told), Gate(music(*[0.25] * 100), 50)
    tapes = {"a.webm": Tape(music(0.25), None), "b": b}
    tapes[feed.stream] = Tape(music(*[0.25] * 50), OSError())
    with rigged(text, told, named(tapes)) as (sound, _):
        sound.feed(0, feed)
        sound.send(Load(3, 0, 3, feed.seconds))
        assert told.wait(Ended)[0].seconds == 60.5
        sound.prepare(next_track(4, "b"), (None, None), told)
        assert b.allow(50) and polls.quiet()
        tapes[feed.stream] = Tape(music(), error)
        sound.feed(0, feed._replace(generation=5, seconds=169.95))
        sound.send(Jump(5, 0, 5, 169.95))
        assert told.wait(Ended, 2)[1].seconds == 169.95
        sound.drop()
        assert polls.rested(2)
    part = {"ready_whole": False, "ready_seconds": 0.5}
    assert reasons(recorded, "feeder.read") == [("transition.next_not_ready", part)]
