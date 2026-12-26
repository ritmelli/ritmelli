import threading

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.mixer import Decoded
from ritmelli.audio.device import Memory
from ritmelli.audio.feeder import Claims, QuickSoundBank
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import (
    DuckGame,
    MonitorMusic,
    QuickSoundDone,
    QuickSoundPlay,
    Tone,
)
from ritmelli.audio.sound import Metered, Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer


class Endless:
    def __init__(self) -> None:
        self.opened: set[tuple[str, float, bool]] = set()

    def __call__(self, stream: str, seconds: float) -> "Endless":
        self.opened.add((stream, seconds, threading.current_thread().daemon))
        if stream == "gone.webm":
            raise FileNotFoundError(stream)
        return self

    def read(self, frames: int) -> NDArray[np.float32]:
        return np.full((frames, 2), 0.5, np.float32)

    def close(self) -> None:
        pass


def done(heard: Heard) -> set[QuickSoundDone]:
    return {event for event, _ in heard if isinstance(event, QuickSoundDone)}


def test_the_ninth_stops_the_oldest_by_name() -> None:
    slots = {10 + n: Decoded(None) for n in range(9)}
    mixer = Metered([Deck(2)], Levels(0.85), slots, lambda: None)
    mixer.inbox.extend(QuickSoundPlay(token=n, slot=10 + n) for n in range(9))
    mixer.render()
    assert list(mixer.outbox) == [QuickSoundDone(token=0, slot=10, ended=False)]


def test_the_tone_is_0_4_s_of_880_hz_at_minus_18_db_past_the_gain_and_duck() -> None:
    mixer = Metered([Deck(2)], Levels(0.85), {}, lambda: None)
    mixer.inbox.extend([DuckGame(db=20.0, frames=48000), Tone(token=1)])
    game = np.concatenate([mixer.render().game.copy() for _ in range(41)])
    t = np.arange(19200) / 48000
    edges = np.minimum(1.0, np.minimum(t, 0.4 - t) / 0.02)
    tone = 10 ** (-18 / 20) * np.sin(2 * np.pi * 880 * t) * edges
    assert np.allclose(game[:19200], tone[:, None], rtol=0, atol=1e-6)
    assert not game[19200:].any()


def test_a_decode_reads_float32_from_0_to_its_seconds_a_failure_or_a_release() -> None:
    endless, memory, heard = Endless(), Memory(), Heard()
    sound = Sound(
        lambda: None, no_dll, endless, drawer(), 12000, Realtime(), heard, None, None
    )
    sound.use(memory, 0)
    sound.start()
    sound.send(MonitorMusic(True, 1.0))
    sound.bank.load(1, "a.webm", 0.051)
    decoded = sound.bank.slots[1]
    sound.bank.load(2, "gone.webm", 15.0)
    sound.send(QuickSoundPlay(4, 1))
    sound.send(QuickSoundPlay(5, 2))
    assert heard.wait(QuickSoundDone, 2)
    sound.stop()
    played = [int((b == 0.5).all(axis=1).sum()) for b in memory.blocks if b.any()]
    assert played == [480] * 5 + [48]
    assert endless.opened == {("a.webm", 0.0, True), ("gone.webm", 0.0, True)}
    assert done(heard) == {QuickSoundDone(4, 1, True), QuickSoundDone(5, 2, True)}
    assert decoded.audio is not None and decoded.audio.dtype == np.float32
    tape = Tape(music(0.5), None)
    bank: QuickSoundBank = QuickSoundBank(
        lambda stream, seconds: bank.release(1) or tape, Claims(), 24, 512
    )
    bank.load(1, "a.webm", 15.0)
    assert tape.closed.wait(1) and not tape.reading.is_set()


def test_after_30_quick_sounds_end_the_bank_keeps_no_slot() -> None:
    heard, tapes = Heard(), [Tape(music(0.5), None) for _ in range(30)]
    sound = Sound(
        lambda: None,
        no_dll,
        opener(*tapes),
        drawer(),
        12000,
        Realtime(),
        heard,
        None,
        None,
    )
    sound.start()
    for slot in range(30):
        sound.bank.load(slot, f"{slot}.webm", 15.0)
        sound.send(QuickSoundPlay(slot, slot))
        if slot % 6 == 5:
            assert heard.wait(QuickSoundDone, slot + 1)
    assert sound.bank.slots == {}
    sound.stop()
    assert done(heard) == {QuickSoundDone(slot, slot, True) for slot in range(30)}
    assert all(tape.closed.is_set() for tape in tapes)
