import json
import sys
import threading
from itertools import count
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.onnx import downbeat
from ritmelli.ports.sound_device import run, start, wasapi, watch
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesNotOpened,
    OpenDevices,
)
from ritmelli.ports.sound_device.run_check_test import AFTER_SETUP, Apart, checked
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.sound_device.start_test import FFMPEG, MODEL, Pc, voiced
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.wasapi_test import NO_MIC, ONLY_A_CABLE, Sd, no_com
from ritmelli.ports.sound_device.watch_test import FIRST
from ritmelli.ports.win_volume.run import Devices

SECRET = "Microfone Secreto (USB)"
ABSENT = f"Couldn't find the device \"{SECRET}\". Check that it's connected."
REFUSED = "Error opening OutputStream: Invalid device"
IN_USE = Sd(0, 1, [(SECRET, 1, 1, 0), (SECRET, 1, 0, 2)], refused=2)


def told(recorded: list[dict[str, Any]]) -> list[tuple[str, bool, str]]:
    assert SECRET not in json.dumps(recorded)
    found: list[tuple[str, bool, str]] = []
    for each in recorded:
        last = [frame for frame in each["fault"]["frames"] if frame["ours"]][-1]
        line = f"{last['file']} {last['function']}"
        found.append((each["where"], each["opens"], line))
    return found


@pytest.mark.parametrize(
    ("sd", "mic", "reason", "opens", "line"),
    [
        (ONLY_A_CABLE, SECRET, ABSENT, False, "wasapi.py _find"),
        (ONLY_A_CABLE, "default", NO_MIC, False, "wasapi.py open_devices"),
        (IN_USE, SECRET, REFUSED, True, "wasapi_test.py OutputStream"),
    ],
)
def test_devices_that_do_not_open_are_told_and_a_missing_one_opens_no_report(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    recorded: list[dict[str, Any]],
    layout: Path,
    sd: Sd,
    mic: str,
    reason: str,
    opens: bool,
    line: str,
) -> None:
    Pc(monkeypatch, None, voiced(lambda: None), 0)
    no_com(monkeypatch)
    for name in ("Sound", "voice_dll", "rescan"):
        monkeypatch.setattr(start, name, mock.Mock())
    monkeypatch.setattr(start, "open_devices", wasapi.open_devices)
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    posted, asked = list[Event](), OpenDevices(mic, "default")
    setup = SoundSetup(mic, "default", FFMPEG, layout, None, None, None)
    request.addfinalizer(start.start(posted.append, setup))
    run.open_devices(asked, posted.append)
    assert posted == [DevicesNotOpened(reason), DevicesFailed(asked, reason)]
    assert told(recorded) == [
        ("devices_at_start", opens, f"ports/sound_device/{line}"),
        ("open_devices", opens, f"ports/sound_device/{line}"),
    ]


def test_a_check_of_the_devices_that_fails_is_told(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    broken = mock.Mock(side_effect=RuntimeError(SECRET))
    monkeypatch.setattr(run, "devices_of", broken)
    checked(Apart(monkeypatch, '{"silent": []}'), AFTER_SETUP)
    line = "ports/sound_device/run.py _check_apart"
    assert told(recorded) == [("check_devices", True, line)]


def test_a_watch_that_fails_30_laps_in_a_row_is_told_once_and_goes_on(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    laps, listed = count(1), threading.Event()

    def read() -> Devices:
        if next(laps) <= 30:
            raise RuntimeError(SECRET)
        return FIRST

    monkeypatch.setattr(watch, "WATCH_S", 0)
    stop = watch.watch(read, lambda _: listed.set())
    went_on = listed.wait(1)
    stop()
    assert went_on
    assert told(recorded) == [("watch", True, "ports/device_fault_test.py read")]


def test_a_downbeat_model_that_does_not_open_is_told(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    opened = mock.Mock(side_effect=RuntimeError(SECRET))
    monkeypatch.setattr("ritmelli.ports.onnx.session.on_cpu", opened)
    assert downbeat.open_downbeat(MODEL) is None
    line = "ports/onnx/downbeat.py open_downbeat"
    assert told(recorded) == [("downbeat", True, line)]
