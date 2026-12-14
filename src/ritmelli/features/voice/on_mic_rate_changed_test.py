import pytest

from ritmelli.audio.effects import MicRateChanged, SendVoicePreset, VoicePresetTaken
from ritmelli.features.voice.on_mic_rate_changed import mic_rate_changed
from ritmelli.features.voice.on_voice_preset_taken import voice_preset_taken
from ritmelli.features.voice.ops.effect import effect
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.preset import preset
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveSettings

BY_ID = {each.id: each for each in effects()}
UNFIT_AT_16000 = effect(
    """
    order = 3
    group = "radio"
    compensation_db = 0
    name = {pt = "Teste", en = "Test"}
    desc = {pt = "Teste", en = "Test"}
    stage = [{kind = "butterworth_highpass", hz = 8000, order = 2}]
    """,
    "locutor",
)


def test_the_effect_on_goes_again_at_the_new_rate_and_its_answer_keeps_it() -> None:
    on = State().put(VoiceState(effect="radio-policia"))
    radio = BY_ID["radio-policia"]
    sent = SendVoicePreset(
        preset(radio, 44100), preset(radio, 48000), lane="voice.preset"
    )
    again = mic_rate_changed(on, MicRateChanged(44100))
    resent = VoiceState(effect="radio-policia", rate=44100, asked="radio-policia")
    assert again == Outcome(State().put(resent), effects=(sent,))
    taken = voice_preset_taken(again.state, VoicePresetTaken(sent, 0, "none"))
    assert taken == Outcome(State().put(VoiceState(effect="radio-policia", rate=44100)))


def test_an_effect_asked_and_not_yet_taken_goes_at_the_new_rate() -> None:
    asked = State().put(VoiceState(asked="eco"))
    eco = BY_ID["eco"]
    sent = SendVoicePreset(preset(eco, 44100), preset(eco, 48000), lane="voice.preset")
    assert mic_rate_changed(asked, MicRateChanged(44100)) == Outcome(
        State().put(VoiceState(rate=44100, asked="eco")), effects=(sent,)
    )


def test_no_effect_asked_and_not_yet_taken_goes_again_empty() -> None:
    asked = State().put(VoiceState(effect="robo", asked="none"))
    assert mic_rate_changed(asked, MicRateChanged(44100)) == Outcome(
        State().put(VoiceState(effect="robo", rate=44100, asked="none")),
        effects=(SendVoicePreset(b"", b"", lane="voice.preset"),),
    )


def test_an_effect_that_does_not_fit_the_new_rate_goes_empty_and_the_app_runs_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "ritmelli.features.voice.ops.preset_of.effects", lambda: (UNFIT_AT_16000,)
    )
    asked = State().put(VoiceState(effect="eco", asked="locutor"))
    sent = SendVoicePreset(b"", preset(UNFIT_AT_16000, 48000), lane="voice.preset")
    again = mic_rate_changed(asked, MicRateChanged(16000))
    resent = VoiceState(effect="eco", rate=16000, asked="locutor")
    assert again == Outcome(State().put(resent), effects=(sent,))
    taken = voice_preset_taken(again.state, VoicePresetTaken(sent, 0, "chain"))
    marked = VoiceState(effect="locutor", rate=16000, used="locutor:1")
    saved = SaveSettings("voice.used", "locutor:1")
    assert taken == Outcome(State().put(marked), effects=(saved,))


def test_the_pedal_on_goes_again_with_the_empty_preset_at_the_new_rate() -> None:
    on = State().put(VoiceState(effect="voice-changer"))
    assert mic_rate_changed(on, MicRateChanged(44100)) == Outcome(
        State().put(
            VoiceState(effect="voice-changer", rate=44100, asked="voice-changer")
        ),
        effects=(SendVoicePreset(b"", b"", lane="voice.preset"),),
    )


def test_with_no_effect_and_nothing_asked_only_the_rate_changes() -> None:
    raw = State().put(VoiceState())
    assert mic_rate_changed(raw, MicRateChanged(44100)) == Outcome(
        State().put(VoiceState(rate=44100))
    )
