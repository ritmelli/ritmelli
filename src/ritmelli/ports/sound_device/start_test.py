import json
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio import live_input, run
from ritmelli.audio.effects import DeckStarted, DrawWaveform, LoadDeck, WaveformDrawn
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Layout
from ritmelli.audio.run_waveform_test import encoded
from ritmelli.audio.sound_test import drawer
from ritmelli.audio.waveform import columns
from ritmelli.kernel import Event
from ritmelli.ports.shared_memory import run as shared_memory
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesNotOpened,
    DevicesOpenedAtStart,
    MicChecked,
)
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.sound_device.wasapi import Opened, Wasapi
from ritmelli.ports.sound_device.watch_test import PLUGGED
from ritmelli.ports.win_volume.run import devices

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows audio devices")

UMC = "IN 1 (BEHRINGER UMC 404HD 192k)"
FFMPEG = Path("ffmpeg.exe")
MODEL = Path("downbeat.onnx")


class Mapping:
    def __init__(self, path: Path, version_ahead: int) -> None:
        self.layout = Layout.parse(path.read_text("utf-8"))
        self.memory = np.zeros(self.layout.size, np.uint8)
        self.record = self.memory.view(self.layout.ring)
        self.record["magia"] = self.layout.magic
        self.record["versao"] = self.layout.version + version_ahead
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


class Pc:
    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        mapping: Mapping | None,
        opened: Opened | Exception,
        target: int | Exception,
    ) -> None:
        self.above_normal = mock.Mock()
        self.sound_thread = mock.Mock(return_value=mock.Mock())

        def open_map(name: str, _size: int) -> Mapping | None:
            return (
                mapping if mapping is not None and name == mapping.layout.map else None
            )

        self.decoder = mock.Mock(return_value=opener(Tape(music(0.5), None)))
        self.waveform_decoder = mock.Mock(return_value=drawer(Tape(music(0.5), None)))
        self.open_devices = mock.Mock(side_effect=[opened])
        self.target_of_mic = mock.Mock(side_effect=[target])
        self.start_volume = mock.Mock(return_value=mock.Mock())
        self.watch = mock.Mock(return_value=mock.Mock())
        self.analysis = mock.Mock()
        self.FileLoudness = mock.Mock()
        for name, fake in vars(self).items():
            monkeypatch.setattr(start, name, fake)
        self.open_existing = mock.Mock(side_effect=open_map)
        monkeypatch.setattr(shared_memory, "open_existing", self.open_existing)
        monkeypatch.setattr(start, "_opened", None)
        monkeypatch.delattr(start, "_last_target", raising=False)
        monkeypatch.setattr(run, "_attached", None)


@pytest.fixture
def layout(pytestconfig: pytest.Config) -> Path:
    return pytestconfig.rootpath / "filter/abi/ring.layout.json"


def voiced(close: Callable[[], None]) -> Opened:
    device = Wasapi(8)
    device.from_mic(np.ones((BLOCK, 1), np.float32))
    return Opened(device, UMC, close, None)


def until(done: Callable[[], bool]) -> bool:
    end = time.monotonic() + 1
    while not done() and time.monotonic() < end:
        time.sleep(0.005)
    return done()


def played() -> int:
    meter = run.meter()
    return 0 if meter is None else meter.frame


def test_a_load_plays_at_the_target_of_the_mic_and_stop_closes_it_after_the_sound(
    monkeypatch: pytest.MonkeyPatch, layout: Path, request: pytest.FixtureRequest
) -> None:
    mapping, seen = Mapping(layout, 0), list[set[threading.Thread]]()
    opened = voiced(lambda: seen.append(set(threading.enumerate())))
    pc = Pc(monkeypatch, mapping, opened, 123)
    posted, load = list[Event](), LoadDeck("a.webm", 0.0, False, None)
    before = set(threading.enumerate())
    stop = start.start(
        posted.append, SoundSetup("in 1", "out 1", FFMPEG, layout, None, MODEL, None)
    )
    request.addfinalizer(stop)
    ours = set(threading.enumerate()) - before
    run.load_deck(load, posted.append)
    assert until(lambda: len(posted) > 2)
    drawn = list[Event]()
    run.draw_waveform(DrawWaveform("b.webm"), drawn.append)
    assert until(lambda: bool(drawn))
    target, voice = int(mapping.record["alvo"][0]), opened.device.voice()
    [(active_mic, post)] = [each.args for each in pc.start_volume.call_args_list]
    [(read, told, _)] = [each.args for each in pc.watch.call_args_list]
    active, used = active_mic(), list(pc.analysis.mock_calls)
    stop()
    with pytest.raises(RuntimeError, match=r"^the sound is not started$"):
        start.reopen("in 1", "out 1")
    told(PLUGGED)
    watched = (read, posted[-1], pc.watch.return_value.call_count)
    assert watched == (devices, DeviceListChanged(**PLUGGED._asdict()), 1)
    assert (*posted[:2], active_mic()) == (
        DevicesOpenedAtStart(UMC, None),
        MicChecked(UMC, True),
        None,
    )
    assert isinstance(posted[2], DeckStarted) and posted[2].of is load
    at_12_khz = encoded(columns(music(0.5).mean(axis=1), 12000))
    assert drawn == [WaveformDrawn(DrawWaveform("b.webm"), at_12_khz)]
    assert (target, voice, used) == (123, None, [mock.call.use(FFMPEG, MODEL)])
    assert len(seen) == 1 and not seen[0] & ours
    sd = sys.modules["sounddevice"]
    assert pc.open_devices.call_args_list == [mock.call(sd, "in 1", "out 1", 8)]
    assert pc.target_of_mic.call_args_list == [mock.call(UMC)]
    ffmpeg = [mock.call(FFMPEG)]
    assert pc.decoder.call_args_list == pc.waveform_decoder.call_args_list == ffmpeg
    ring = mock.call(mapping.layout.map, mapping.layout.size)
    assert (
        [c for c in pc.open_existing.call_args_list if c.args[0] == mapping.layout.map],
        {
            c.args
            for c in pc.open_existing.call_args_list
            if c.args[0] != mapping.layout.map
        },
        mapping.closed,
    ) == ([ring], {(start.LIVE_INPUT, live_input.SIZE)}, 1)
    assert pc.above_normal.call_count == pc.sound_thread.return_value.call_count == 1
    stops = pc.start_volume.return_value.call_count, pc.analysis.close.call_count
    assert (active, post, stops) == (UMC, posted.append, (1, 1))
    assert (
        pc.FileLoudness.call_args_list,
        pc.FileLoudness.return_value.stop.call_count,
    ) == (ffmpeg, 1)


def test_with_no_ring_the_sound_plays_by_the_clock_and_writes_no_m1_line(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    opened, log = voiced(lambda: None), tmp_path / "m1.jsonl"
    Pc(monkeypatch, None, opened, 0)
    stop = start.start(
        list[Event]().append, SoundSetup(UMC, None, FFMPEG, layout, log, None, None)
    )
    request.addfinalizer(stop)
    assert until(lambda: played() >= RATE // 5)
    meter = run.meter()
    stop()
    assert meter is not None and (meter.ring, meter.readers) == (False, 0)
    assert not log.exists()


def test_a_ring_of_another_version_is_closed_and_its_failure_is_an_m1_line(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    mapping, log = Mapping(layout, 1), tmp_path / "m1.jsonl"
    pc = Pc(monkeypatch, mapping, voiced(lambda: None), 123)
    stop = start.start(
        list[Event]().append, SoundSetup(UMC, None, FFMPEG, layout, log, None, None)
    )
    request.addfinalizer(stop)
    assert until(log.exists)
    stop()
    line = json.loads(log.read_text("utf-8").splitlines()[0])
    ring = mock.call(mapping.layout.map, mapping.layout.size)
    opens = pc.open_existing.call_args_list.count(ring)
    assert opens and (line["event"], mapping.closed) == ("RingFailed", opens)
    assert line["reason"].startswith(f"the ring has magic {mapping.layout.magic:#x}")


@pytest.mark.parametrize("after_opening", [False, True])
def test_devices_that_fail_leave_the_sound_running_on_no_device_at_target_0(
    monkeypatch: pytest.MonkeyPatch,
    layout: Path,
    request: pytest.FixtureRequest,
    after_opening: bool,
) -> None:
    mapping, closed = Mapping(layout, 0), list[None]()
    mapping.record["alvo"] = 77
    opened = voiced(lambda: closed.append(None))
    error = OSError("Error opening InputStream: Unanticipated host error")
    pc = Pc(monkeypatch, mapping, *((opened, error) if after_opening else (error, 123)))
    posted = list[Event]()
    before = set(threading.enumerate())
    stop = start.start(
        posted.append, SoundSetup(UMC, None, FFMPEG, layout, None, None, None)
    )
    request.addfinalizer(stop)
    ours = set(threading.enumerate()) - before
    assert until(lambda: played() >= RATE // 5)
    target, voice = int(mapping.record["alvo"][0]), opened.device.voice()
    stop()
    no_mic = pc.start_volume.call_args.args[0]()
    assert (posted, no_mic) == ([DevicesNotOpened(str(error))], None)
    assert (target, voice is not None, len(closed)) == (0, True, after_opening)
    assert ours and not any(thread.is_alive() for thread in ours)


def test_with_no_voz_dll_a_chain_is_missing_and_one_line_says_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dll, chain = mock.Mock(), mock.Mock()
    dll.chain.side_effect = [3, chain]
    monkeypatch.setattr(start, "voice_dll", mock.Mock(side_effect=[None, dll]))
    missing, present = start.chain_of(), start.chain_of()
    said = capsys.readouterr().err
    made = (missing(b"fx"), present(b"fx"), present(b"fx"))
    assert made == ("missing", "refused 3", chain)
    assert said == "voice effect: no voz.dll, so only the filter runs it\n"
    assert dll.chain.call_args_list == [mock.call(b"fx", 48000)] * 2
