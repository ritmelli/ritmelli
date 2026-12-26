import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.feeder_test import music
from ritmelli.audio.messages import BLOCK, AutoGain, DeckGain, DuckGame, Load, MusicGain
from ritmelli.audio.sound import Metered

LIFT = 10 ** (6 / 20)


def metered(*commands: DeckGain) -> tuple[Metered, Deck]:
    deck = Deck(2)
    mixer = Metered([deck], Levels(0.85), {}, lambda: None)
    load = Load(token=1, deck=0, generation=1, seconds=0.0)
    mixer.inbox.extend([MusicGain(level=1.0), load, *commands])
    mixer.render()
    return mixer, deck


def test_the_gain_rises_6_db_in_1_s_and_auto_gain_off_takes_it_back() -> None:
    mixer, deck = metered()
    asked = {1: DeckGain(deck=0, db=6.0), 101: AutoGain(on=False)}
    heard: list[float] = []
    for block in range(202):
        mixer.inbox.extend([asked[block]] if block in asked else [])
        assert deck.put(1, music(0.25))
        heard.append(float(mixer.render().game[96, 0]) / 0.25)
    expected = [1.0, LIFT**0.5, LIFT, LIFT**0.5, 1.0]
    assert heard[1::50] == pytest.approx(expected)


def test_the_music_comes_back_from_a_duck_at_20_db_in_1_s() -> None:
    mixer, deck = metered()
    assert deck.put(1, music(0.25))
    mixer.render()
    mixer.inbox.append(DuckGame(db=20.0, frames=BLOCK))
    heard: list[float] = []
    for _ in range(101):
        assert deck.put(1, music(0.25))
        heard.append(float(mixer.render().game[-1, 0]) / 0.25)
    assert heard[::50] == pytest.approx([0.1, 0.1**0.5, 1.0])


def test_the_limiter_looks_96_frames_ahead_and_lets_go_in_0_15_s() -> None:
    mixer, deck = metered(DeckGain(deck=0, db=6.0))
    peak = 2 * BLOCK + 200
    audio = np.full((20 * BLOCK, 2), 0.25, np.float32)
    audio[peak] = 1.0
    out: list[NDArray[np.float32]] = []
    for block in np.split(audio, 20):
        assert deck.put(1, block)
        out.append(mixer.render().game[:, 0].copy())
    heard = np.concatenate(out)
    assert (heard[peak - 1], heard[peak + 96]) == pytest.approx((0.25 * LIFT, 1.0))
    assert heard[peak] < 0.25 * LIFT
    lets_go = heard[peak + 96 + np.array([3600, 7200])] / (0.25 * LIFT)
    assert lets_go == pytest.approx([1 / LIFT + 0.25, 1.0])
