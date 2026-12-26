import sys
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import MuteVoice
from ritmelli.audio.messages import BLOCK
from ritmelli.kernel import Event
from ritmelli.ports.sound_device import headphones, start, wasapi, watch
from ritmelli.ports.sound_device.effects import OpenDevices
from ritmelli.ports.sound_device.run import open_devices
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.sound_device.start_test import FFMPEG, Mapping, Pc, until, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi_test import (
    HEADSET_MIC,
    HEADSET_OUT,
    MONITOR,
    PortAudioError,
    Sd,
    Stream,
    no_com,
)
from ritmelli.ports.win_volume.run import Devices

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

WINDOWS_CLOCK_STEP_S = 0.016
BOTH = Devices((HEADSET_MIC,), (HEADSET_OUT,), HEADSET_MIC, HEADSET_OUT)


def published(mapping: Mapping) -> tuple[int, int]:
    """What the next lap of the sound writes for the filter: the target and the mute."""
    target, mute = mapping.record["alvo"], mapping.record["sem_voz"]
    target[0] = mute[0] = 0
    until(lambda: bool(target[0] and mute[0]))
    return int(target[0]), int(mute[0])


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch, layout: Path) -> tuple[Mapping, Sd, Pc]:
    mapping, sd = Mapping(layout, 0), Sd(1, 2)
    fakes = Pc(monkeypatch, mapping, voiced(lambda: None), 123)
    fakes.target_of_mic.side_effect = None
    fakes.target_of_mic.return_value = 123
    no_com(monkeypatch)
    monkeypatch.setattr(start, "open_devices", wasapi.open_devices)
    monkeypatch.setattr(start, "rescan", mock.Mock())
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    return mapping, sd, fakes


def started(
    layout: Path, request: pytest.FixtureRequest, fakes: Pc
) -> tuple[Any, list[Event]]:
    posted = list[Event]()
    setup = SoundSetup("default", "default", FFMPEG, layout, None, None, None)
    request.addfinalizer(start.start(posted.append, setup))
    return fakes.watch.call_args.args[2], posted


def test_headphones_that_ended_open_again_alone_when_the_list_has_them(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    request: pytest.FixtureRequest,
    recorded: list[dict[str, Any]],
    pc: tuple[Mapping, Sd, Pc],
) -> None:
    _, sd, fakes = pc
    look, posted = started(layout, request, fakes)
    monkeypatch.setattr(headphones, "HEADPHONES_AGAIN_S", 0)
    said, mic, out = posted.copy(), 3, 2
    reopened = partial(start.reopen, "default", "default")

    def ends() -> None:
        sd.streams[-1].end()

    def refused() -> None:
        sd.refused = 1
        with pytest.raises(PortAudioError):
            reopened()

    laps: list[tuple[Callable[[], object], Devices, list[int]]] = [
        (ends, BOTH._replace(outputs=(MONITOR,)), []),
        (list, BOTH._replace(inputs=()), [out]),
        (list, BOTH, []),
        (reopened, BOTH, [mic, out]),
        (start.one_mic_setup.acquire, BOTH, []),
        (ends, BOTH, []),
        (start.one_mic_setup.release, BOTH, [out]),
        (partial(start.reopen, "default", None), BOTH, [mic]),
        (refused, BOTH, [mic]),
    ]
    seen: list[list[int]] = []
    for before, listed, _ in laps:
        already = len(sd.streams)
        before()
        look(listed)
        seen.append([each.settings["device"] for each in sd.streams[already:]])
    assert seen == [expected for *_, expected in laps]
    assert (posted, recorded) == (said, [])


def test_headphones_taken_by_another_program_leave_the_target_and_the_mute_of_the_mic(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    request: pytest.FixtureRequest,
    recorded: list[dict[str, Any]],
    pc: tuple[Mapping, Sd, Pc],
) -> None:
    (mapping, sd, fakes), during = pc, list[tuple[int, int]]()
    output, now, again = sd.OutputStream, mock.Mock(), headphones.HEADPHONES_AGAIN_S
    worked = again + 3 * watch.WATCH_S - WINDOWS_CLOCK_STEP_S

    def opens(**settings: Any) -> Stream:
        if len(sd.streams) > 1:
            during.append(published(mapping))
        stream = output(**settings)
        if len(during) == 2:
            stream.failure = TypeError("a mistake of the code")
        return stream

    monkeypatch.setattr(sd, "OutputStream", opens)
    look, posted = started(layout, request, fakes)
    run.mute_voice(MuteVoice(True), posted.append)
    assert until(lambda: bool(mapping.record["sem_voz"][0]))
    monkeypatch.setattr(headphones, "monotonic", now)
    said, seen = posted.copy(), list[tuple[int, int, str]]()
    sd.refused = 1
    for now.return_value in (0, again - 1, again, worked, worked + again - 1):
        sd.streams[-1].end()
        look(BOTH)
        seen.append((len(during), len(sd.streams), sd.streams[-1].state))
    muted = (123, 1)
    failed = [(1, 2, "closed"), (1, 2, "closed"), (2, 3, "closed")]
    assert (seen, posted) == ([*failed, (3, 4, "open"), (3, 4, "open")], said)
    assert [*during, published(mapping)] == [muted] * 4
    assert sd.streams[0].state == "open"
    monkeypatch.setattr(sd, "OutputStream", output)
    sd.refused = 1
    open_devices(OpenDevices("default", "default"), posted.append)
    told = [(each["where"], each["opens"]) for each in recorded]
    assert told == [("watch", False), ("watch", True), ("open_devices", True)]


def test_a_choice_of_device_waits_for_the_headphones_that_are_opening(
    layout: Path,
    request: pytest.FixtureRequest,
    pc: tuple[Mapping, Sd, Pc],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, sd, fakes = pc
    output, log = sd.OutputStream, list[str]()
    choice = threading.Thread(target=start.reopen, args=("default", None))

    def opens(**settings: Any) -> Stream:
        if len(sd.streams) > 1:
            choice.start()
            choice.join(0.1)
            log.append("opened")
        return output(**settings)

    def rescanned(_: object) -> None:
        log.append("rescan")

    monkeypatch.setattr(start, "rescan", rescanned)
    monkeypatch.setattr(sd, "OutputStream", opens)
    look, _ = started(layout, request, fakes)
    sd.streams[1].settings["finished_callback"]()
    look(BOTH)
    choice.join(1)
    assert log == ["opened", "rescan"]
    states = [stream.state for stream in sd.streams]
    assert states == ["closed", "closed", "closed", "open"]


def test_headphones_back_play_from_now_and_not_what_was_queued_until_they_opened(
    pc: tuple[Mapping, Sd, Pc], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, sd, _ = pc
    output, played = sd.OutputStream, np.ones((3, BLOCK, 2), np.float32)

    def starts(stream: Stream) -> None:
        stream.settings["callback"](played[0])

    def opens(**settings: Any) -> Stream:
        settings["callback"].__self__.headphones(np.ones((BLOCK, 2), np.float32))
        return output(**settings)

    monkeypatch.setattr(sd, "OutputStream", opens)
    monkeypatch.setattr(Stream, "start", starts)
    opened = wasapi.open_devices(sd, "default", "default", 2)
    assert opened.output is not None
    sd.streams[1].settings["finished_callback"]()
    opened.device.headphones(np.full((BLOCK, 2), 2, np.float32))
    opened.output.open_again(BOTH.outputs)
    opened.device.headphones(np.full((BLOCK, 2), 4, np.float32))
    for block in played[1:]:
        sd.streams[2].settings["callback"](block)
    assert [float(block.max()) for block in played] == [0.0, 4.0, 0.0]
