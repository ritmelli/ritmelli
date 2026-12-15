from typing import Any

import pytest

from ritmelli.features.voice.ops.effect import Stage, VoiceEffectDefinition, effect

ECHO = """
order = 4
group = "ambiente"
compensation_db = 2.7
name = {pt = "Eco", en = "Echo"}
desc = {pt = "Repete o final.", en = "Repeats the end."}
"""
TWO_STAGES = """
stage = [{kind = "peak", hz = 1800, gain_db = 6, q = 1.2}, {kind = "gain", db = -4}]
"""
LOOK = 'look = {icon = "spiral"}'


def test_an_effect_with_no_stage_has_an_empty_chain_and_with_no_look_none() -> None:
    words = ("Eco", "Echo", "Repete o final.", "Repeats the end.")
    echo = VoiceEffectDefinition("eco", 4, "ambiente", *words, 2.7, (), (), None)
    assert effect(ECHO, "eco") == echo


def test_an_effect_keeps_its_stages_frozen_in_order() -> None:
    peak = Stage("peak", {"hz": 1800, "gain_db": 6, "q": 1.2})
    echo = effect(ECHO.replace('"ambiente"', '"personagem"') + TWO_STAGES, "eco")
    assert echo.stages == (peak, Stage("gain", {"db": -4}))
    for each, field in ((echo, "order"), (echo.stages[0], "kind")):
        with pytest.raises(AttributeError, match="cannot delete field"):
            delattr(each, field)
    numbers: Any = echo.stages[1].numbers
    with pytest.raises(TypeError, match="does not support item assignment"):
        numbers["db"] = 99


def test_a_toml_out_of_shape_raises_with_the_name_of_the_effect() -> None:
    broken = (
        ECHO + "order = 5",
        ECHO + "colour = 1",
        ECHO.replace("order = 4", "order = true"),
        ECHO.replace("order = 4", 'order = "4"'),
        ECHO.replace("2.7", "true"),
        ECHO.replace("2.7", '"2.7"'),
        ECHO.replace('"Eco"', "1"),
        ECHO.replace('"Echo"', "1"),
        ECHO.replace('"ambiente"', '"ambient"'),
        ECHO + '[[stage]]\nkind = "gain"\ndb = true',
        ECHO + "[[stage]]\nkind = 1\ndb = -4",
        ECHO.replace('"Echo"', '"Echo", es = "Eco"'),
        ECHO.replace("desc =", "# desc ="),
        ECHO.replace('"Repeats the end."', '"Repeats the end.", es = "Repite"'),
        ECHO.replace('"Repete o final."', "1"),
        ECHO.replace('"Repeats the end."', "1"),
        ECHO + "stage = 1",
        ECHO + "extra = 1",
        ECHO + LOOK.replace('"spiral"', "1"),
        ECHO + LOOK.replace('"spiral"', '""'),
        ECHO + LOOK.replace("}", ', size = "big"}'),
    )
    for text in broken:
        with pytest.raises(ValueError, match=r"^eco: "):
            effect(text, "eco")
