import json
import struct
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import opened
from ritmelli.ports.shared_memory import raw_voice_area
from ritmelli.ports.shared_memory.raw_voice_area import AreaOpener

LAYOUT = Path(__file__).parents[4] / "filter/abi/raw_voice.layout.json"
MIC = 2568488211


class FakeArea:
    """The layout in a folder, and the area as the filter writes it. Each map of it that
    `trusted` gives has no memory to read once it closed, and does not close again."""

    def __init__(self, abi: Path, name: str) -> None:
        data = json.loads(LAYOUT.read_text("utf-8")) | {"map": name}
        self.file = abi / LAYOUT.name
        self.text = json.dumps(data, ensure_ascii=False)
        self.file.write_text(self.text, "utf-8")
        self.map, self.magic, self.version = name, data["magic"], data["version"]
        whole = data["RawVoiceArea"]
        self.offsets = {each["name"]: each["offset"] for each in whole["fields"]}
        self.memory = np.zeros(whole["size"], np.uint8)
        self.maps: list[mock.Mock] = []
        self.vouched, self.ticks = True, mock.Mock(return_value=5_000_000_003)

    def put(self, field: str, form: str, *values: float) -> None:
        struct.pack_into(form, self.memory, self.offsets[field], *values)

    def trusted(self, name: str, size: int) -> mock.Mock | None:
        assert (name, size) == (self.map, len(self.memory))
        if not self.vouched:
            return None
        made = mock.Mock(memory=self.memory.view())
        made.memory.flags.writeable = False
        made.close.side_effect = lambda: delattr(made, "memory")
        self.maps.append(made)
        return made

    def closed(self) -> list[int]:
        return [made.close.call_count for made in self.maps]


@pytest.fixture
def area(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeArea:
    """Diagnostics holds no repeated fault back here, so one told twice shows."""
    made = FakeArea(tmp_path, "Local\\RitmelliTest\u00e9")
    monkeypatch.setattr(raw_voice_area, "trusted", made.trusted)
    monkeypatch.setattr(raw_voice_area, "tick_ms", made.ticks)
    monkeypatch.setattr("ritmelli.diagnostics.calls.AGAIN_S", 0.0)
    return made


@pytest.fixture
def ring() -> Ring:
    made, _ = opened(LAYOUT.with_name("ring.layout.json").read_text("utf-8"))
    made.session_voice(7)
    made.target(MIC)
    return made


def faults(recorded: list[dict[str, Any]]) -> list[tuple[str, str, bool]]:
    return [(each["where"], each["fault"]["type"], each["opens"]) for each in recorded]


def test_a_layout_it_cannot_use_is_told_once_and_never_opens_an_area(
    area: FakeArea, ring: Ring, recorded: list[dict[str, Any]]
) -> None:
    area.put("magic", "<II", area.magic, area.version)
    for broken in (
        None,
        "no layout",
        area.text.replace('"written", "offset": 133144', '"written", "offset": 133148'),
        area.text.replace('"RAW_VOICE_BLOCKS"', '"BLOCKS"'),
    ):
        area.file.unlink()
        if broken is not None:
            area.file.write_text(broken, "utf-8")
        opener = AreaOpener(area.file.parent)
        area.file.write_text(area.text, "utf-8")
        assert [opener.open(ring), opener.open(ring)] == [None, None]
    kinds = "FileNotFoundError", "JSONDecodeError", "ValueError", "KeyError"
    assert faults(recorded) == [("load", kind, True) for kind in kinds]
    assert area.maps == []


def test_an_area_opens_once_windows_vouches_for_it_and_gives_the_voice(
    area: FakeArea, ring: Ring, recorded: list[dict[str, Any]]
) -> None:
    area.put("magic", "<II", area.magic, area.version)
    area.vouched = False
    opener = AreaOpener(area.file.parent)
    area.file.unlink()
    assert opener.open(ring) is None
    area.vouched = True
    given = opener.open(ring)
    assert given is not None
    area.put("samples", "<3f", 0.25, -0.5, 1.0)
    area.put("blocks", "<qqIIII", 0, 5_000_000_000, 7, MIC, 48000, 3)
    area.put("written", "<q", 1)
    assert given[0].raw_voice().pcm.tolist() == [0.25, -0.5, 1.0]
    assert area.ticks.called
    given[1]()
    assert opener.open(ring) is not None
    assert (area.closed(), recorded) == ([1, 0], [])


def test_an_area_that_is_not_ready_yet_is_told_to_nobody_and_opens_on_a_later_try(
    area: FakeArea, ring: Ring, recorded: list[dict[str, Any]]
) -> None:
    opener = AreaOpener(area.file.parent)
    assert opener.open(ring) is None
    area.put("version", "<I", area.version)
    assert opener.open(ring) is None
    area.put("magic", "<I", area.magic)
    assert opener.open(ring) is not None
    assert (area.closed(), recorded) == ([1, 1, 0], [])


def test_an_area_of_another_version_is_told_once_and_each_map_of_it_closes(
    area: FakeArea, ring: Ring, recorded: list[dict[str, Any]]
) -> None:
    opener = AreaOpener(area.file.parent)
    other = area.magic, area.version + 1
    for marks in ((area.magic & 0xFF000000, area.version), other, other):
        area.put("magic", "<II", *marks)
        assert opener.open(ring) is None
        assert faults(recorded) == [("load", "ValueError", True)]
    area.put("version", "<I", area.version)
    assert opener.open(ring) is not None
    assert area.closed() == [1, 1, 1, 0]
