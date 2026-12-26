import json
import sys
import threading
from mmap import mmap
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4

import pytest

from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.audio.ring import Layout
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.raw_mic.run import RawMic
from ritmelli.ports.raw_mic.run_test import whole
from ritmelli.ports.shared_memory.filter_ring_test import Filter
from ritmelli.ports.shared_memory.run import open_existing, tick_ms

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shared memory")


@pytest.mark.timeout(25)
def test_the_threads_hear_a_ring_made_after_them_and_the_close_waits_no_hung_read(
    tmp_path: Path, text: str
) -> None:
    hangs, answered = threading.Event(), threading.Event()

    def muted() -> bool:
        if hangs.is_set():
            answered.wait(15)
        return False

    named = json.loads(text) | {"map": rf"Local\RitmelliTest{uuid4().hex}"}
    layout, heard = Layout.parse(json.dumps(named)), list[RawBlock]()
    (tmp_path / "ring.layout.json").write_text(json.dumps(named), "utf-8")
    mic = RawMic.open(tmp_path, lambda _target: muted)
    threads = [each for each in threading.enumerate() if each.name in ("look", "hear")]
    assert [each.daemon for each in threads] == [True, True]
    mic.allow(True)
    with mmap(-1, layout.size, tagname=layout.map):
        view = open_existing(layout.map, layout.size)
        assert view is not None
        ring = Filter(layout, view.memory)
        ring.record["pista_reservado"], ring.record["versao"] = 7, layout.version + 1
        sleep(1.25)
        assert mic.blocked == "no_filter"
        ring.record["versao"], end = layout.version, perf_counter() + 10
        while len(heard) < 20 and perf_counter() < end:
            ring.record["batida_app"] = ring.record["voz_batida"] = tick_ms()
            ring.say(480, tick_ms())
            sleep(0.01)
            heard += mic.take()
        view.close()
    sleep(0.3)
    assert mic.blocked == "app_stopped"
    with mmap(-1, layout.size, tagname=layout.map) as again:
        assert int.from_bytes(again[:4], "little") == layout.magic
        hangs.set()
        sleep(0.3)
        assert mic.blocked == "windows_mute"
        mic.close()
        alive = [each.name for each in threads if each.is_alive()]
        assert (alive, mic.blocked) == (["hear"], "no_filter")
    assert open_existing(layout.map, layout.size) is None
    answered.set()
    for each in threads:
        each.join(5)
        assert not each.is_alive()
    whole([each for each in heard if each.generation == heard[-1].generation])
