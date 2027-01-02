import numpy as np
import pytest

from ritmelli.ports.sound_device import effects, wasapi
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
    posted.clear()
    game.blocks.clear()
    ring.open_devices(ring.ASKED, posted.append)
    assert game.hears_music() and game.targets() == [ring.OLD] and ring.beep(posted)
    alone = effects.DevicesOpened(ring.ASKED, None, None)
    assert posted[:-1] == [ring.FilterReaderLost(), alone]
    taken = [each.device.voice() is None for each in (first, with_mic, last)]
    assert taken == [False, True, False]
