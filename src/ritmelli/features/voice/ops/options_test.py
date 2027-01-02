import tomllib
from dataclasses import asdict
from importlib.resources import files

from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.state import EffectLook, VoiceEffectOption


def test_the_list_holds_each_effect_in_order_with_its_name_in_en_group_look_and_delay() -> (
    None
):
    folder = files("ritmelli.features.voice") / "effects"
    tomls = [each for each in folder.iterdir() if each.name.endswith(".toml")]
    written = {each.name: tomllib.loads(each.read_text("utf-8")) for each in tomls}
    in_order = sorted(written.items(), key=lambda item: item[1]["order"])
    listed = options()
    assert [
        (f"{each.id}.toml", each.name, each.group, each.look and asdict(each.look))
        for each in listed
    ] == [
        (name, each["name"]["en"], each["group"], each.get("look"))
        for name, each in in_order
    ]
    alien = EffectLook("alien")
    assert VoiceEffectOption("alien", "Alien", "personagem", alien, 16) in listed
