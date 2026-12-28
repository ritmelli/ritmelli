import threading

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import run
from ritmelli.audio.effects import FileReleased, LoadDeck, StopDeck
from ritmelli.audio.feeder import Claims, Feed
from ritmelli.audio.feeder_test import Frozen, Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import Load, Released
from ritmelli.audio.run_test import Recorded
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.kernel import Event


class Closing:
    def __init__(self, claims: Claims) -> None:
        self._claims = claims
        self.seen: list[list[Released]] = []

    def read(self, frames: int) -> NDArray[np.float32] | None:
        return None

    def close(self) -> None:
        self.seen.append(self._claims.released())


def test_a_decoder_closed_twice_gives_one_released_after_its_close_returned() -> None:
    claims = Claims()
    inner = Closing(claims)
    decoder = claims.track("a.webm", inner)
    decoder.close()
    decoder.close()
    assert (inner.seen, claims.released()) == ([[]], [Released(stream="a.webm")])


def test_two_decoders_of_one_stream_give_one_released_when_the_second_closes() -> None:
    claims = Claims()
    first = claims.track("a.webm", Tape(music(), None))
    second = claims.track("a.webm", Tape(music(), None))
    first.close()
    open_one = claims.released()
    second.close()
    assert (open_one, claims.released()) == ([], [Released(stream="a.webm")])


def test_a_hold_puts_the_released_off_until_its_drop() -> None:
    claims = Claims()
    decoder = claims.track("a.webm", Tape(music(), None))
    claims.hold("a.webm")
    decoder.close()
    held = claims.released()
    claims.drop("a.webm")
    assert (held, claims.released()) == ([], [Released(stream="a.webm")])


def test_the_streams_do_not_mix() -> None:
    claims = Claims()
    file = claims.track("a.webm", Tape(music(), None))
    stream = claims.track("https://b", Tape(music(), None))
    stream.close()
    first = claims.released()
    file.close()
    assert (first, claims.released()) == (
        [Released(stream="https://b")],
        [Released(stream="a.webm")],
    )


def test_a_reload_of_the_stream_on_the_deck_holds_it_until_the_stop_closed_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(run, "_attached", None)
    assert run.holds("a.webm", True)
    first, second = Frozen(), Frozen()
    posted, arrived = list[tuple[Event, bool]](), threading.Event()

    def post(event: Event) -> None:
        posted.append((event, second.closed.is_set()))
        arrived.set()

    tape, waveforms = opener(first, second), drawer()
    sound = Sound(
        lambda: None,
        no_dll,
        tape,
        waveforms,
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    meter = Recorded()
    run.attach(sound, post, meter.measure)
    sound.start()
    run.load_deck(LoadDeck("a.webm", 0.0, False, None), post)
    assert first.reading.wait(1)
    run.load_deck(LoadDeck("a.webm", 30.0, False, None), post)
    assert second.reading.wait(1)
    assert run.holds("A.webm", False)
    assert not run.holds("b.webm", True)
    run.stop_deck(StopDeck(), post)
    assert meter.killed == ["a.webm"]
    meter.asked[0][1](None)
    assert arrived.wait(1)
    sound.stop()
    assert not run.holds("a.webm", True)
    assert posted == [(FileReleased(stream="a.webm"), True)]


def test_each_deck_holds_its_own_file_and_a_halt_lets_go_of_that_one_only() -> None:
    first, second, heard = Tape(music(0.5), None), Frozen(), Heard()
    tape = opener(first, second)
    sound = Sound(
        lambda: None, no_dll, tape, drawer(), 12000, Realtime(), heard, None, None
    )
    sound.start()
    sound.feed(0, Feed(1, "a.webm", 0.0, False, False))
    sound.send(Load(7, 0, 1, 0.0))
    assert first.closed.wait(1)
    sound.feed(1, Feed(1, "b.webm", 0.0, False, False))
    assert second.reading.wait(1)
    sound.halt(1)
    assert heard.wait(Released, 1)
    sound.halt(0)
    assert heard.wait(Released, 2)
    sound.stop()
    released = [event for event, _ in heard if isinstance(event, Released)]
    assert released == [Released(stream="b.webm"), Released(stream="a.webm")]
