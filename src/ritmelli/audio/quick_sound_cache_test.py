import threading

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.feeder import Claims, Feed
from ritmelli.audio.feeder_test import Frozen, Tape, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import RATE, QuickSoundDone, QuickSoundPlay, Released
from ritmelli.audio.quick_sound_test import Endless
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.audio.tuning import PUMP_HZ


class Gate(Endless):
    def __init__(self) -> None:
        super().__init__()
        self.threads: list[threading.Thread] = []
        self.asked = threading.Event()
        self.reading = threading.Event()
        self.go = threading.Event()

    def __call__(self, stream: str, seconds: float) -> "Gate":
        self.threads.append(threading.current_thread())
        self.asked.set()
        super().__call__(stream, seconds)
        return self

    def read(self, frames: int) -> NDArray[np.float32]:
        self.reading.set()
        self.go.wait(1)
        return super().read(frames)


def idle() -> Sound:
    return Sound(
        lambda: None, no_dll, opener(), drawer(), 12000, Realtime(), Heard(), None, None
    )


def sized(mib: int) -> NDArray[np.float32]:
    return np.broadcast_to(np.float32(0.0), (mib * 2**20 // 8, 2))


def test_the_cache_keeps_24_sounds_and_the_25th_drops_the_oldest() -> None:
    bank = idle().bank
    sounds = [np.zeros((1, 2), np.float32) for _ in range(25)]
    for n in range(24):
        bank.cache(f"{n}.webm", 15.0, sounds[n])
    bank.load(0, "0.webm", 15.0)
    bank.cache("24.webm", 15.0, sounds[24])
    for slot, n in enumerate((1, 0, 24), start=1):
        bank.load(slot, f"{n}.webm", 15.0)
    loaded = zip(range(4), (0, 1, 0, 24), strict=True)
    kept = [bank.slots[slot].audio is sounds[n] for slot, n in loaded]
    assert kept == [True, False, True, True]


def test_the_cache_holds_512_mib_and_drops_the_oldest_at_513() -> None:
    bank = idle().bank
    first, second, third = sized(256), sized(256), sized(1)
    bank.cache("a.webm", 15.0, first)
    bank.cache("b.webm", 15.0, second)
    bank.load(1, "a.webm", 15.0)
    bank.cache("c.webm", 15.0, third)
    for slot, stream in enumerate(("b.webm", "c.webm", "a.webm"), start=2):
        bank.load(slot, stream, 15.0)
    loaded = zip(range(1, 5), (first, second, third, first), strict=True)
    kept = [bank.slots[slot].audio is audio for slot, audio in loaded]
    assert kept == [True, False, True, True]


def test_one_stream_at_15_s_and_at_120_s_is_two_sounds_in_either_order() -> None:
    bank = idle().bank
    asked = [("a.webm", 15.0), ("a.webm", 120.0), ("b.webm", 120.0), ("b.webm", 15.0)]
    sounds = [np.zeros((1, 2), np.float32) for _ in asked]
    for (stream, seconds), audio in reversed([*zip(asked, sounds, strict=True)]):
        bank.cache(stream, seconds, audio)
    for slot, (stream, seconds) in enumerate(asked):
        bank.load(slot, stream, seconds)
    kept = [bank.slots[slot].audio is audio for slot, audio in enumerate(sounds)]
    assert kept == [True] * 4


def test_a_decode_that_gave_nothing_or_that_its_release_cut_short_is_not_kept() -> None:
    gate = Gate()
    bank = Sound(
        lambda: None, no_dll, gate, drawer(), 12000, Realtime(), Heard(), None, None
    ).bank
    bank.load(1, "gone.webm", 15.0)
    assert gate.asked.wait(1)
    gate.threads[0].join()
    gone = bank.slots[1].audio
    bank.load(3, "cut.webm", 15.0)
    assert gate.reading.wait(1)
    cut = bank.slots[3]
    bank.release(3)
    gate.go.set()
    gate.threads[1].join()
    bank.load(2, "gone.webm", 15.0)
    bank.load(4, "cut.webm", 15.0)
    again = (bank.slots[2].audio is gone, bank.slots[4].audio is cut.audio)
    assert again == (False, False)


def test_a_quick_sound_from_the_cache_holds_its_file_to_its_end_like_the_deck() -> None:
    deck, heard = Frozen(), Heard()
    three_pump_ticks = np.full((int(3 * RATE / PUMP_HZ), 2), 0.5, np.float32)
    tape = opener(Tape(three_pump_ticks, None), deck)
    sound = Sound(
        lambda: None, no_dll, tape, drawer(), 12000, Realtime(), heard, None, None
    )
    sound.start()
    sound.bank.load(1, "a.webm", 15.0)
    first = sound.bank.slots[1]
    sound.send(QuickSoundPlay(1, 1))
    assert heard.wait(Released, 1)
    sound.bank.load(2, "a.webm", 15.0)
    hot = sound.bank.slots[2].audio is first.audio
    sound.send(QuickSoundPlay(2, 2))
    assert heard.wait(Released, 2)
    sound.feed(0, Feed(1, "a.webm", 0.0, False, False))
    assert deck.reading.wait(1)
    sound.bank.load(3, "a.webm", 15.0)
    sound.send(QuickSoundPlay(3, 3))
    assert heard.wait(QuickSoundDone, 3)
    sound.bank.load(4, "b.webm", 15.0)
    sound.send(QuickSoundPlay(4, 4))
    assert heard.wait(Released, 3)
    sound.halt(0)
    assert heard.wait(Released, 4)
    sound.stop()
    told = [event for event, _ in heard if isinstance(event, QuickSoundDone | Released)]
    done = [QuickSoundDone(token=n, slot=n, ended=True) for n in range(1, 5)]
    a, b = Released(stream="a.webm"), Released(stream="b.webm")
    assert hot
    assert told == [done[0], a, done[1], a, done[2], done[3], b, a]


def test_a_stop_lets_go_of_a_quick_sound_and_its_file_once_its_decoder_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[Claims] = []

    def counted() -> Claims:
        made.append(Claims())
        return made[-1]

    monkeypatch.setattr("ritmelli.audio.sound.Claims", counted)
    gate = Gate()
    sound = Sound(
        lambda: None, no_dll, gate, drawer(), 12000, Realtime(), Heard(), None, None
    )
    sound.bank.cache("b.webm", 15.0, np.full((720000, 2), 0.5, np.float32))
    sound.start()
    sound.bank.load(1, "a.webm", 15.0)
    sound.send(QuickSoundPlay(1, 1))
    assert gate.reading.wait(1)
    sound.bank.load(2, "b.webm", 15.0)
    sound.send(QuickSoundPlay(2, 2))
    sound.stop()
    reading = made[0].released()
    gate.go.set()
    gate.threads[0].join()
    closed = made[0].released()
    assert (reading, closed) == ([Released("b.webm")], [Released("a.webm")])
