from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.state import EffectLook, VoiceEffectOption


def test_the_list_holds_each_effect_in_order_with_its_name_in_en_group_look_and_delay() -> (
    None
):
    listed = options()
    alien = EffectLook("alien")
    assert (len(listed), listed[0].name, listed[-2], listed[-1].name) == (
        12,
        "Police radio",
        VoiceEffectOption("alien", "Alien", "personagem", alien, 16),
        "Blown speaker",
    )
