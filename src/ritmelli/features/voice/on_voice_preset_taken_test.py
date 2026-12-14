from ritmelli.audio.effects import NO_FILTER, SendVoicePreset, VoicePresetTaken
from ritmelli.features.voice.on_voice_preset_taken import voice_preset_taken
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.kernel import Outcome, Rejected, State, message
from ritmelli.ports.voice_changer.effects import StopVoiceChanger
from ritmelli.storage.effects import SaveSettings

SENT = SendVoicePreset(b"preset", b"app", lane="voice.preset")
VOICES = ("deep", "high")
USED = (SaveSettings("voice.used", "eco:1"),)


def test_the_filter_refuses_the_preset_so_the_voice_goes_with_no_effect() -> None:
    asked = State().put(VoiceState(effect="robo", asked="eco"))
    refused = voice_preset_taken(asked, VoicePresetTaken(SENT, 1, "none"))
    assert refused == Outcome(
        State().put(VoiceState(effect="none")), rejected=Rejected("voice.refused")
    )
    assert message(voice_preset_taken.__module__, "voice.refused").text == (
        "Couldn't turn on the voice effect. Your voice goes to the game with no effect."
    )


def test_with_nothing_asked_an_answer_of_the_filter_changes_nothing() -> None:
    marked = State().put(VoiceState(effect="eco"))
    assert voice_preset_taken(marked, VoicePresetTaken(SENT, 0, "none")) == Outcome(
        marked
    )


def test_with_no_filter_the_chain_of_the_app_marks_the_effect_and_none_enters() -> None:
    asked = State().put(VoiceState(effect="robo", asked="eco"))
    none = State().put(VoiceState(effect="eco", asked="none"))
    chain = voice_preset_taken(asked, VoicePresetTaken(SENT, NO_FILTER, "chain"))
    empty = voice_preset_taken(none, VoicePresetTaken(SENT, NO_FILTER, "none"))
    assert (chain, empty) == (
        Outcome(State().put(VoiceState(effect="eco", used="eco:1")), effects=USED),
        Outcome(State().put(VoiceState(effect="none"))),
    )


def test_with_no_voz_dll_the_effect_goes_back_to_none_and_says_to_reinstall() -> None:
    asked = State().put(VoiceState(effect="robo", asked="eco", pedal=Pedal(VOICES)))
    missing = [
        voice_preset_taken(asked, VoicePresetTaken(SENT, error, "missing"))
        for error in (NO_FILTER, 0)
    ]
    raw = State().put(VoiceState(effect="none", pedal=Pedal(VOICES)))
    assert missing == [Outcome(raw, rejected=Rejected("voice.no_voice_dll"))] * 2
    assert message(voice_preset_taken.__module__, "voice.no_voice_dll").text == (
        "Ritmelli's voz.dll file is missing, so voice effects won't work on this"
        " microphone. Your voice still reaches the game as usual. Reinstall Ritmelli."
    )


def test_the_filter_refuses_and_the_chain_of_the_app_marks_the_effect() -> None:
    asked = State().put(VoiceState(effect="robo", asked="eco"))
    chain = voice_preset_taken(asked, VoicePresetTaken(SENT, 1, "chain"))
    marked = State().put(VoiceState(effect="eco", used="eco:1"))
    assert chain == Outcome(marked, effects=USED)


def test_with_no_filter_the_pedal_stops_the_voice_changer_and_says_it_needs_the_filter() -> (
    None
):
    listening = Pedal(VOICES, "listening", 0.5)
    asked = State().put(
        VoiceState(effect="eco", asked="voice-changer", pedal=listening)
    )
    refused = voice_preset_taken(asked, VoicePresetTaken(SENT, NO_FILTER, "none"))
    assert refused == Outcome(
        State().put(VoiceState(pedal=Pedal(VOICES))),
        effects=(StopVoiceChanger(lane="voice.changer"),),
        rejected=Rejected("voice.changer.filter"),
    )
