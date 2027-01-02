from collections.abc import Iterator

import numpy as np
import pytest

from ritmelli.ports.sound_device import effects, wasapi
from ritmelli.ports.sound_device import reopen_ring_test as ring
from ritmelli.ports.sound_device.reopen_ring_test import game as game
from ritmelli.ports.sound_device.reopen_ring_test import layout as layout
from ritmelli.ports.sound_device.reopen_ring_test import started as started
from ritmelli.ports.sound_device.wasapi_test import DEVICES, HEADSET_OUT, Sd, no_com


@pytest.mark.parametrize("headphones", ["default", HEADSET_OUT])
def test_with_no_microphone_the_headphones_open_alone_and_play_with_no_voice(
    monkeypatch: pytest.MonkeyPatch, headphones: str
) -> None:
    no_com(monkeypatch)
    only_a_cable, no_input = Sd(1, 2, DEVICES[:3]), Sd(-1, 0, DEVICES[2:3])
    for sd in (only_a_cable, no_input):
        opened = wasapi.open_devices(sd, "default", headphones, 8)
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
        assert sd.streams == [stream]


def test_headphones_that_open_alone_keep_the_target_the_mute_and_the_music(
    started: ring.Started, game: ring.Game
) -> None:
    heard, at_start = list[bool](), ring.voiced(lambda: None)._replace(mic=None)
    alone = ring.voiced(lambda: None)._replace(mic=None)

    def outcomes() -> Iterator[wasapi.Opened]:
        yield at_start
        heard.append(ring.until(lambda: game.targets() == [0]))
        yield ring.voiced(lambda: None)
        heard.append(ring.until(lambda: game.blocks[-1] == (ring.OLD, 1)))
        game.blocks.clear()
        yield alone

    posted = started(outcomes(), [ring.OLD])
    ring.audio.mute_voice(ring.MuteVoice(on=True), posted.append)
    ring.open_devices(ring.ASKED, posted.append)
    ring.open_devices(ring.ASKED, posted.append)
    heard.append(game.hears_music())
    assert (heard, {*game.blocks}) == ([True] * 3, {(ring.OLD, 1)})
    told = [each for each in posted if each.__module__ == effects.__name__]
    checked = effects.MicChecked(ring.UMC, True)
    alone_again = effects.DevicesOpened(ring.ASKED, None, None)
    at_first = effects.DevicesOpenedAtStart(None, None)
    assert told == [at_first, ring.OPENED, checked, alone_again]
    left = [each.device.voice() is not None for each in (at_start, alone)]
    assert left == [True, True]
