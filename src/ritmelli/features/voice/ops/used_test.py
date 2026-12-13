from ritmelli.features.voice.ops.pedal import PEDAL
from ritmelli.features.voice.ops.used import counted
from ritmelli.features.voice.state import VoiceState
from ritmelli.storage.effects import SaveSettings


def test_the_chosen_effect_counts_once_more_and_the_most_used_comes_first() -> None:
    tied = VoiceState(effect="robo", used="robo:1,eco:1")
    assert counted(tied, "eco") == (
        VoiceState(effect="robo", used="eco:2,robo:1"),
        (SaveSettings("voice.used", "eco:2,robo:1"),),
    )


def test_a_first_use_counts_one_after_the_effects_used_as_often() -> None:
    assert counted(VoiceState(used="eco:2,robo:1"), "catedral") == (
        VoiceState(used="eco:2,robo:1,catedral:1"),
        (SaveSettings("voice.used", "eco:2,robo:1,catedral:1"),),
    )


def test_none_the_voice_changer_and_the_effect_already_on_count_nothing() -> None:
    voice = VoiceState(effect="eco", used="eco:1")
    chosen = [counted(voice, each) for each in ("none", PEDAL, "eco")]
    assert chosen == [(voice, ())] * 3


def test_a_count_that_does_not_read_starts_again_empty() -> None:
    unread = [
        counted(VoiceState(used=used), "robo") for used in ("eco:2,robo:x", "eco:2,:3")
    ]
    again = (VoiceState(used="robo:1"), (SaveSettings("voice.used", "robo:1"),))
    assert unread == [again] * 2
