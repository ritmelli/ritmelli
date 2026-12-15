import re
import struct

import pytest

from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.preset import preset

DRAWING = re.compile(r"^  \"?([\w-]+)\"?: '", re.MULTILINE)


def test_the_effects_load_each_with_its_own_order_names_and_an_icon_of_the_set(
    pytestconfig: pytest.Config,
) -> None:
    script = pytestconfig.rootpath / "ui" / "src" / "pieces" / "icons.js"
    drawings = script.read_text("utf-8").split("const DRAWINGS = {")[1].split("\n};")[0]
    names = set(DRAWING.findall(drawings))
    loaded = effects()
    assert len({each.order for each in loaded}) == len(loaded)
    assert all(each.name_pt and each.name_en for each in loaded)
    undrawn = [each.id for each in loaded if each.look and each.look.icon not in names]
    assert undrawn == []


def test_each_effect_writes_its_preset_at_48000_and_44100_hz() -> None:
    for each in effects():
        for rate in (48000.0, 44100.0):
            assert preset(each, rate)[8:16] == struct.pack("<d", rate), each.id
