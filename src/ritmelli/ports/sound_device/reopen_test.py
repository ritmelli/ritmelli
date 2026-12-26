import sys
import threading
import types
from collections.abc import Callable, Iterable
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.audio.device import Device
from ritmelli.audio.sound import Sound
from ritmelli.kernel import Emit, Event
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.sound_device.start_test import FFMPEG, UMC, Mapping, Pc, voiced
from ritmelli.ports.sound_device.wasapi import Opened

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

REREAD = ("com", "terminate", "initialize")


def logged(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    log: list[str] = []
    use = Sound.use

    def used(sound: Sound, device: Device, target: int) -> None:
        log.append(f"use {type(device).__name__} {target}")
        use(sound, device, target)

    portaudio = types.SimpleNamespace(
        _terminate=lambda: log.append("terminate"),
        _initialize=lambda: log.append("initialize"),
    )
    monkeypatch.setattr(Sound, "use", used)
    enter_com = "ritmelli.ports.sound_device.rescan.enter_com"
    monkeypatch.setattr(enter_com, lambda: log.append("com"))
    monkeypatch.setitem(sys.modules, "sounddevice", portaudio)
    return log


def closing(log: list[str], n: int) -> Opened:
    return voiced(lambda: log.append(f"close {n}"))


def started(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    log: list[str],
    outcomes: Iterable[Opened | Exception],
    targets: Iterable[int | Exception],
    mapping: Mapping | None = None,
    post: Emit = lambda _event: None,
) -> Callable[[], None]:
    left = iter(outcomes)

    def open_devices(_sd: object, mic: str, headphones: str | None, _: int) -> Opened:
        log.append(f"open {mic} {headphones}")
        outcome = next(left)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    pc = Pc(monkeypatch, mapping, voiced(lambda: None), 0)
    pc.open_devices.side_effect = open_devices
    pc.target_of_mic.side_effect = targets
    monkeypatch.setattr(start, "_sound", None)
    layout = request.config.rootpath / "filter/abi/ring.layout.json"
    setup = SoundSetup("in 1", "out 1", FFMPEG, layout, None, None, None)
    stop = start.start(post, setup)
    request.addfinalizer(stop)
    return stop


def test_two_reopens_keep_the_sound_threads_and_read_the_list_again_after_each_close(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    log = logged(monkeypatch)
    monkeypatch.setattr(Sound, "meter", mock.Mock(return_value=None))
    first, second, third = (closing(log, n) for n in (1, 2, 3))
    before = set(threading.enumerate())
    stop = started(monkeypatch, request, log, [first, second, third], [123, 456, 789])
    ours = set(threading.enumerate()) - before
    assert start.reopen("in 2", "out 2") == (second, 456)
    start.reopen("in 3", None)
    assert set(threading.enumerate()) - before == ours
    stop()
    assert log == [
        "open in 1 out 1",
        "use Wasapi 123",
        "use Nothing 0",
        "close 1",
        *REREAD,
        "open in 2 out 2",
        "use Wasapi 456",
        "use Nothing 0",
        "close 2",
        *REREAD,
        "open in 3 None",
        "use Wasapi 789",
        "close 3",
    ]


@pytest.mark.parametrize("after_opening", [False, True])
def test_a_reopen_that_fails_raises_its_cause_on_no_device_and_the_next_one_opens(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, after_opening: bool
) -> None:
    log = logged(monkeypatch)
    first, candidate, third = (closing(log, n) for n in (1, 2, 3))
    error = OSError("Error opening InputStream: Unanticipated host error")
    outcomes = [first, candidate if after_opening else error, third]
    targets = [123, error, 456] if after_opening else [123, 456]
    stop = started(monkeypatch, request, log, outcomes, targets)
    with pytest.raises(OSError) as raised:
        start.reopen("in 2", None)
    start.reopen("in 3", None)
    stop()
    candidate_closed = ["close 2"] if after_opening else []
    assert raised.value is error
    assert log == [
        "open in 1 out 1",
        "use Wasapi 123",
        "use Nothing 0",
        "close 1",
        *REREAD,
        "open in 2 None",
        *candidate_closed,
        "use Nothing 123",
        "use Nothing 0",
        *REREAD,
        "open in 3 None",
        "use Wasapi 456",
        "close 3",
    ]


def test_a_reopen_before_the_start_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(start, "_sound", None)
    with pytest.raises(RuntimeError) as raised:
        start.reopen(UMC, None)
    assert str(raised.value) == "the sound is not started"


def test_the_sound_takes_the_journal_folder_of_the_setup(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    made = mock.Mock(wraps=Sound)
    monkeypatch.setattr(start, "Sound", made)
    Pc(monkeypatch, None, voiced(lambda: None), 0)
    layout = request.config.rootpath / "filter/abi/ring.layout.json"
    setup = SoundSetup(UMC, None, FFMPEG, layout, None, None, tmp_path)
    request.addfinalizer(start.start(list[Event]().append, setup))
    assert made.call_args.args[-1] == tmp_path
