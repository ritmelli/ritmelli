import sys
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import MuteVoice
from ritmelli.audio.messages import BLOCK
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import headphones, start, wasapi
from ritmelli.ports.sound_device.reopen_test import BOTH
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.sound_device.start_test import (
    FFMPEG,
    Mapping,
    Pc,
    until,
    voiced,
)
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi_test import Sd, Stream, no_com

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")


def published(mapping: Mapping) -> tuple[int, int]:
    """What the next lap of the sound writes for the filter: the target and the mute."""
    target, mute = mapping.record["alvo"], mapping.record["sem_voz"]
    target[0] = mute[0] = 0
    until(lambda: bool(target[0] and mute[0]))
    return int(target[0]), int(mute[0])


def test_headphones_taken_by_another_program_leave_the_target_and_the_mute_of_the_mic(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    request: pytest.FixtureRequest,
    recorded: list[dict[str, Any]],
) -> None:
    mapping, sd, during = Mapping(layout, 0), Sd(1, 2), list[tuple[int, int]]()
    output = sd.OutputStream

    def opens(**settings: Any) -> Stream:
        if len(sd.streams) > 1:
            during.append(published(mapping))
        return output(**settings)

    pc = Pc(monkeypatch, mapping, voiced(lambda: None), 123)
    no_com(monkeypatch)
    now = mock.Mock()
    monkeypatch.setattr(headphones, "monotonic", now)
    monkeypatch.setattr(start, "open_devices", wasapi.open_devices)
    monkeypatch.setattr(sd, "OutputStream", opens)
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    setup = SoundSetup("default", "default", FFMPEG, layout, None, None, None)
    posted = list[Event]()
    request.addfinalizer(start.start(posted.append, setup))
    [(_, _, look)] = [each.args for each in pc.watch.call_args_list]
    run.mute_voice(MuteVoice(True), posted.append)
    assert until(lambda: bool(mapping.record["sem_voz"][0]))
    [_, taken], said = sd.streams, posted.copy()
    sd.refused = 2
    taken.end()
    seen: list[tuple[int, int, tuple[int, int]]] = []
    for seconds in (0, 4, 5, 10, 99):
        now.return_value = seconds
        look(BOTH)
        seen.append((len(during), len(sd.streams), published(mapping)))
    muted = (123, 1)
    tries_and_streams = [(1, 2), (1, 2), (2, 2), (3, 3), (3, 3)]
    assert during == [muted] * 3
    assert seen == [(*each, muted) for each in tries_and_streams]
    states = [stream.state for stream in sd.streams]
    assert (states, posted) == (["open", "closed", "open"], said)
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [("headphones_again", False)]


def test_headphones_back_play_from_now_and_not_what_was_queued_while_they_were_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_com(monkeypatch)
    sd = Sd(1, 2)
    opened = wasapi.open_devices(sd, "default", "default", 2)
    assert opened.output is not None
    sd.streams[1].end()
    for level in (1, 2, 3):
        opened.device.headphones(np.full((BLOCK, 2), level, np.float32))
    opened.output.open_again()
    opened.device.headphones(np.full((BLOCK, 2), 4, np.float32))
    played = np.zeros((2, BLOCK, 2), np.float32)
    for block in played:
        sd.streams[2].settings["callback"](block)
    opened.close()
    assert [float(block.max()) for block in played] == [4.0, 0.0]
    assert [stream.state for stream in sd.streams] == ["closed"] * 3
