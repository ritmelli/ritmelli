import io
import json
import sys
from pathlib import Path
from threading import Event
from typing import NoReturn
from unittest import mock

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.ring import Layout, Ring
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.voice_changer.converter import Converter
from ritmelli.audio.voice_changer.converter_test import Fake, reference_and_models
from ritmelli.audio.voice_changer.tuning import BATCH
from ritmelli.ports.shared_memory import run as shared_memory
from ritmelli.ports.voice_changer import child

LAYOUT = Path(__file__).parents[4] / "filter/abi/ring.layout.json"
END = 'end {{"batches": 0, "dry_outs": 0, "convert_ms_max": 0.0, "mic_rate": {}, '
Captured = pytest.CaptureFixture[str]


def ring_in_memory() -> tuple[Ring, NDArray[np.void]]:
    return opened(LAYOUT.read_text("utf-8"))


def broken(_feeds: object) -> NoReturn:
    raise RuntimeError("placa é")


def served(converter: Converter, stopped: Event) -> list[int]:
    ring, record = ring_in_memory()
    record["voz"][0, : 2 * int(BATCH)] = 0.1
    record["voz_taxa"], record["voz_escrito"] = 48000, 2 * int(BATCH)
    heartbeats_at_the_close: list[int] = []

    def close_ring() -> None:
        heartbeats_at_the_close.append(int(record["pista_batida"][0]))

    done = child.serve((ring, close_ring), converter, None, stopped)
    return [done, *heartbeats_at_the_close]


def test_stop_or_the_end_of_the_input_stops_and_nothing_past_stop_is_read() -> None:
    lines = iter(["noise\n", "stop\n", "after\n"])
    stopped, ended = Event(), Event()
    child.listen(lines, stopped)
    child.listen(iter(["noise\n"]), ended)
    assert (stopped.is_set(), list(lines), ended.is_set()) == (True, ["after\n"], True)


def test_a_stop_or_an_error_closes_the_ring_once_after_the_writer_then_ends(
    capfd: Captured, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(child, "sound_thread", lambda: lambda: None)
    stopped = Event()
    stopped.set()
    done = served(Converter(*reference_and_models(), 3.5), stopped)
    reference, models = reference_and_models()
    failing = Converter(reference, models._replace(f0=Fake({}, broken)), -2)
    done += served(failing, Event())
    said = "error convert RuntimeError: placa \\xe9\n"
    ends = END.format(0) + '"semitone_shift": 3.5}\n'
    ends += END.format(48000) + '"semitone_shift": -2}\n'
    assert (*capfd.readouterr(), done) == (said, ends, [0, NOW, 0, NOW])


def test_a_ring_of_another_version_ends_the_child_with_its_map_let_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout.parse(LAYOUT.read_text("utf-8"))
    mapped = mock.Mock(memory=np.zeros(layout.size, np.uint8))
    record = mapped.memory.view(layout.ring)
    record["magia"], record["versao"] = layout.magic, layout.version + 1
    opens = mock.Mock(side_effect=[None, mapped])
    monkeypatch.setattr(shared_memory, "open_existing", opens)
    monkeypatch.setattr(child, "RING_WAIT_STEP_S", 0)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    (tmp_path / "voz.json").write_text('{"tom_hz": 220}', "utf-8")
    asked = {"voice_engine": "", "voice": str(tmp_path), "speaker_hz": None}
    with pytest.raises(ValueError, match=f"and version {layout.version + 1},"):
        child.main([json.dumps({**asked, "layout": str(LAYOUT)})])
    assert (opens.call_count, mapped.close.call_count) == (2, 1)
