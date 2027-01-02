from unittest import mock

import numpy as np
import pytest

from ritmelli.audio.effects import DeckStarted
from ritmelli.ports.sound_device import effects, start, wasapi
from ritmelli.ports.sound_device import reopen_ring_test as ring
from ritmelli.ports.sound_device.reopen_ring_test import game as game
from ritmelli.ports.sound_device.reopen_ring_test import layout as layout
from ritmelli.ports.sound_device.reopen_ring_test import started as started
from ritmelli.ports.sound_device.wasapi_test import DEVICES, HEADSET_OUT, Sd, no_com


def test_with_no_microphone_the_headphones_open_alone_and_play_with_no_voice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_com(monkeypatch)
    sd = Sd(1, 2, DEVICES[:3])
    opened = wasapi.open_devices(sd, "default", "default", 8)
    [stream] = sd.streams
    played = np.zeros((ring.BLOCK, 2), np.float32)
    opened.device.from_mic(np.ones((ring.BLOCK, 1), np.float32))
    opened.port.headphones(np.full((ring.BLOCK, 2), 0.5, np.float32))
    stream.settings["callback"](played)
    assert (opened.mic, opened.headphones) == (None, HEADSET_OUT)
    assert (played == 0.5).all() and opened.port.voice() is None
    opened.close()
    assert stream.state == "closed"
    with pytest.raises(LookupError, match=effects.NO_MICROPHONE):
        wasapi.open_devices(sd, "default", None, 8)


def test_headphones_that_open_alone_keep_the_target_and_tell_no_reader(
    started: ring.Started, game: ring.Game
) -> None:
    first, last = (ring.voiced(lambda: None)._replace(mic=None) for _ in range(2))
    with_mic = ring.voiced(lambda: None)
    posted = started([first, with_mic, last], [ring.OLD])
    assert ring.until(lambda: game.targets() == [0])
    ring.open_devices(ring.ASKED, posted.append)
    assert ring.until(lambda: posted[-1] == ring.FilterReaderBack())
    started_alone = effects.DevicesOpenedAtStart(None, None)
    checked = effects.MicChecked(ring.UMC, True)
    assert posted[:-1] == [started_alone, ring.OPENED, checked]
    ring.audio.set_music_gain(ring.SetMusicGain(1.0), posted.append)
    ring.audio.load_deck(ring.SONG, posted.append)
    assert ring.until(lambda: isinstance(posted[-1], DeckStarted))
    posted.clear()
    game.blocks.clear()
    ring.open_devices(ring.ASKED, posted.append)
    assert game.hears_music() and game.targets() == [ring.OLD] and ring.beep(posted)
    alone = effects.DevicesOpened(ring.ASKED, None, None)
    assert posted[:-1] == [ring.FilterReaderLost(), alone]
    taken = [each.device.voice() is None for each in (first, with_mic, last)]
    assert taken == [False, True, False]


def test_an_effect_with_no_answer_is_sent_again_only_once_the_microphone_is_back(
    monkeypatch: pytest.MonkeyPatch, started: ring.Started, game: ring.Game
) -> None:
    """The filter that answers it comes with the microphone. Sent again before that, it
    would tell whoever picked it that something newer took its place."""
    game.mapping.record["voz_taxa"], game.answers = ring.RATE, False
    first, *alone, back = (ring.voiced(lambda: None) for _ in range(4))
    alone = [each._replace(mic=None) for each in alone]
    posted = started([first, *alone, back], [ring.OLD] * 2)
    at_start = [*ring.AT_START, ring.RATE_TOLD, ring.FilterReaderBack()]
    assert ring.until(lambda: posted == at_start) and game.gets_effect(posted)
    waits, effect_on = list[float](), (ring.OLD, 0, len(ring.EFFECT.data))
    monkeypatch.setattr(start, "time", mock.Mock(sleep=waits.append))
    assert ring.until(lambda: game.blocks[-1] == effect_on)
    game.blocks.clear()
    posted.clear()
    for _ in alone:
        ring.open_devices(ring.ASKED, posted.append)
    opened = effects.DevicesOpened(ring.ASKED, None, None)
    assert (posted, waits) == ([ring.FilterReaderLost(), opened, opened], [])
    posted.clear()
    ring.open_devices(ring.ASKED, posted.append)
    checked = effects.MicChecked(ring.UMC, True)
    told = [ring.RATE_TOLD, ring.FilterReaderBack(), ring.OPENED, checked]
    assert (posted, waits) == (told, [ring.ANSWER_S])
    assert ring.until(lambda: len(game.blocks) > 5) and {*game.blocks} == {effect_on}
