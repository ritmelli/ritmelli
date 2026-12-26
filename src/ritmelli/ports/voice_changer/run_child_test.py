import json
import mmap
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio.ring import Layout
from ritmelli.kernel import Event
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.shared_memory import run as shared_memory
from ritmelli.ports.shared_memory.run import open_existing
from ritmelli.ports.sound_device.start_test import Mapping
from ritmelli.ports.voice_changer import effects, run
from ritmelli.ports.voice_changer.child_serve_test import LAYOUT
from ritmelli.ports.voice_changer.run_test import Heard, prepare_two_voices

TALKS = (
    "import sys, time; print('ready\\nlistening 0.500\\nmeasured 150.0 2.00\\nerror"
    " card x', flush=True); said = sys.stdin.readline(); time.sleep(0.3);"
    " sys.exit(0 if said == 'stop\\n' else 3)"
)
QUITS = "print('ready')"
DEAF = "import time; print('ready', flush=True); time.sleep(10)"
ASKED = effects.StartVoiceChanger("deep", None)
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows processes")


class Opened(list[Child]):
    def __init__(self) -> None:
        super().__init__()
        self.script = ""
        self.events: list[Event] = []
        self.ended = threading.Event()

    def open(
        self, argv: list[str], heard: Heard, said: Callable[[str], None], timeout: None
    ) -> Child:
        def heard_then_ended(line: str | None) -> None:
            heard(line)
            if line is None:
                self.ended.set()

        child = [sys.executable, "-c", self.script]
        self.append(open_child(child, heard_then_ended, said, timeout))
        return self[-1]

    def start(self, script: str) -> None:
        self.script = script
        run.start_voice_changer(ASKED, self.events.append)
        assert run.voice_changers[-1][1].ready.wait(5)

    def stop(self) -> None:
        run.stop_voice_changer(effects.StopVoiceChanger(), self.events.append)

    def heard(self) -> list[Event]:
        assert self.ended.wait(5)
        return self.events


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Iterator[Opened]:
    each = Opened()
    prepare_two_voices(monkeypatch, each.open, lambda layout: None)
    yield each
    for child in each:
        child.kill()


@windows
@pytest.mark.timeout(10)
def test_a_child_that_talks_gives_its_events_and_the_stop_of_the_app_waits_its_exit(
    opened: Opened,
) -> None:
    opened.start(TALKS)
    run.stop()
    assert opened[0].wait(0) == 0
    assert opened.heard() == [
        effects.VoiceChangerListening(ASKED, 0.5),
        effects.VoiceChangerMeasured(ASKED, 150.0),
        effects.VoiceChangerFailed(ASKED, "card"),
    ]


@windows
@pytest.mark.timeout(10)
def test_a_stop_after_the_child_quit_raises_nothing(opened: Opened) -> None:
    opened.start(QUITS)
    assert opened[0].wait(5) == 0
    assert opened.heard() == [effects.VoiceChangerFailed(ASKED, "ended")]
    opened.stop()


@windows
@pytest.mark.timeout(10)
def test_a_child_deaf_to_stop_is_killed_after_the_stop_time(
    opened: Opened, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "STOP_S", 0.5)
    opened.start(DEAF)
    began = time.monotonic()
    opened.stop()
    assert time.monotonic() - began >= 0.45 and opened[0].wait(0) == 1
    assert (opened[0].cause, opened.heard()) == ("late", [])


@windows
def test_voice_track_off_turns_a_test_ring_off_lets_it_go_and_needs_no_ring(
    pytestconfig: pytest.Config, tmp_path: Path
) -> None:
    filter_layout = pytestconfig.rootpath / "filter/abi/ring.layout.json"
    data = json.loads(filter_layout.read_text("utf-8"))
    data["map"] = f"Local\\RitmelliTestVoice-{uuid.uuid4().hex}"
    layout = tmp_path / "ring.layout.json"
    layout.write_text(json.dumps(data), "utf-8")
    parsed = Layout.parse(layout.read_text("utf-8"))
    with mmap.mmap(-1, parsed.size, tagname=parsed.map) as made:
        record = np.frombuffer(made, np.uint8).view(parsed.ring)
        record["magia"], record["versao"] = parsed.magic, parsed.version
        record["pista_ligada"] = 1
        run.voice_track_off(layout)
        voice_track_on = int(record["pista_ligada"][0])
        del record
    run.voice_track_off(layout)
    assert voice_track_on == 0
    assert open_existing(parsed.map, parsed.size) is None


def test_voice_track_off_lets_go_of_a_ring_of_another_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mapped = Mapping(LAYOUT, 1)
    monkeypatch.setitem(sys.modules, "_winapi", mock.MagicMock())
    monkeypatch.setattr(shared_memory, "Mapped", mock.Mock(return_value=mapped))
    with pytest.raises(ValueError, match=f"and version {mapped.layout.version + 1},"):
        run.voice_track_off(LAYOUT)
    assert mapped.closed == 1
