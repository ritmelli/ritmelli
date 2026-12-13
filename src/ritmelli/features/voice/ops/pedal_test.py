from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.ops.pedal import started, switched, with_pedal
from ritmelli.features.voice.state import (
    EffectLook,
    Pedal,
    VoiceEffectOption,
    VoiceState,
)
from ritmelli.kernel import Message
from ritmelli.ports.voice_changer.effects import StartVoiceChanger, StopVoiceChanger

TWO = Pedal(("deep", "high"))
FAILED = Message("voice.failed", {}, "Failed.")


def test_the_alien_stays_and_the_pedal_comes_last_with_its_look_and_its_delay() -> None:
    listed = options()
    pedal = with_pedal(lambda: 380.0)
    look = EffectLook(
        "#4B2245", "#EBCB7A", "VOX", "wide", "plain", "voice-changer", "#582250"
    )
    assert listed[10].id == "alien"
    assert pedal == (
        *listed,
        VoiceEffectOption("voice-changer", "Voice changer", "personagem", look, 380.0),
    )


def test_the_pedal_starts_the_voice_changer_with_the_chosen_voice_or_the_first() -> (
    None
):
    chosen = VoiceState(effect="eco", pedal=TWO, pedal_voice="high", speaker_hz=110.0)
    asked = VoiceState(effect="voice-changer", asked="eco", pedal=TWO)
    assert switched(chosen, "voice-changer") == (
        StartVoiceChanger("high", 110.0, lane="voice.changer"),
    )
    assert switched(asked, "voice-changer") == (
        StartVoiceChanger("deep", None, lane="voice.changer"),
    )


def test_leaving_the_pedal_on_or_asked_stops_the_voice_changer() -> None:
    on = VoiceState(effect="voice-changer", pedal=TWO)
    asked = VoiceState(effect="eco", asked="voice-changer", pedal=TWO)
    stop = (StopVoiceChanger(lane="voice.changer"),)
    assert (switched(on, "none"), switched(asked, "robo")) == (stop, stop)


def test_the_pedal_again_or_another_effect_off_the_pedal_asks_nothing() -> None:
    on = VoiceState(effect="eco", asked="voice-changer", pedal=TWO)
    off = VoiceState(effect="voice-changer", asked="eco", pedal=TWO)
    assert (switched(on, "voice-changer"), switched(off, "robo")) == ((), ())


def test_a_start_asks_to_say_something_only_with_no_speaker_pitch() -> None:
    listening = Pedal(("deep", "high"), "listening", 0.5, FAILED)
    assert (started(listening, None), started(listening, 120.0)) == (
        Pedal(("deep", "high"), "say"),
        Pedal(("deep", "high")),
    )
