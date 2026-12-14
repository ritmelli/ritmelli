from dataclasses import replace

import pytest

from ritmelli.audio.effects import SendVoicePreset
from ritmelli.features.voice.on_mic_rate_changed_test import UNFIT_AT_16000
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.ops.pedal import with_pedal
from ritmelli.features.voice.ops.preset import preset
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.features.voice.voice_effect import VoiceEffect
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.ports.voice_changer.effects import StartVoiceChanger, StopVoiceChanger
from ritmelli.testing import run, sent

SENT = sent(VoiceEffect)
ECHO = next(each for each in effects() if each.id == "eco")
ALIEN = next(each for each in effects() if each.id == "alien")
LISTED = options()
WITH_PEDAL = with_pedal(lambda: 380.0)
EMPTY = SendVoicePreset(b"", b"", lane="voice.preset")
VOICES = ("deep", "high")


def test_an_effect_sends_its_preset_at_the_rate_of_the_microphone() -> None:
    before = VoiceState(effect="robo", rate=44100, effects=LISTED)
    assert run(before, VoiceEffect("eco")) == Outcome(
        State().put(VoiceState(effect="robo", rate=44100, effects=LISTED, asked="eco")),
        reply_on=SendVoicePreset(
            preset(ECHO, 44100), preset(ECHO, 48000), lane="voice.preset"
        ),
    )


def test_the_pedal_sends_no_preset_and_starts_the_voice_changer_and_none_stops_it() -> (
    None
):
    failed = Message("voice.failed", {}, "Failed.")
    off = VoiceState(
        effect="robo",
        effects=WITH_PEDAL,
        pedal=Pedal(VOICES, error=failed),
        pedal_voice="high",
    )
    on = replace(
        off, effect="voice-changer", pedal=Pedal(VOICES, "listening", 0.5, failed)
    )
    assert run(off, VoiceEffect("voice-changer")) == Outcome(
        State().put(replace(off, pedal=Pedal(VOICES, "say"), asked="voice-changer")),
        effects=(StartVoiceChanger("high", None, lane="voice.changer"),),
        reply_on=EMPTY,
    )
    pitched = replace(off, speaker_hz=110.0)
    assert run(pitched, VoiceEffect("voice-changer")) == Outcome(
        State().put(replace(pitched, pedal=Pedal(VOICES), asked="voice-changer")),
        effects=(StartVoiceChanger("high", 110.0, lane="voice.changer"),),
        reply_on=EMPTY,
    )
    assert run(on, SENT) == Outcome(
        State().put(replace(on, pedal=Pedal(VOICES, error=failed), asked="none")),
        effects=(StopVoiceChanger(lane="voice.changer"),),
        reply_on=EMPTY,
    )


def test_the_alien_with_the_pedal_stops_it_an_unknown_id_refuses_an_unfit_one_goes_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    on = VoiceState(effect="voice-changer", effects=WITH_PEDAL, pedal=Pedal(VOICES))
    alien = run(on, VoiceEffect("alien"))
    monkeypatch.setattr(
        "ritmelli.features.voice.ops.preset_of.effects", lambda: (UNFIT_AT_16000,)
    )
    voice = VoiceState(effect="eco", rate=16000, effects=WITH_PEDAL)
    before = State().put(voice)
    unknown = run(before, VoiceEffect("nope"))
    unfit = run(before, VoiceEffect("locutor"))
    assert alien == Outcome(
        State().put(replace(on, asked="alien")),
        effects=(StopVoiceChanger(lane="voice.changer"),),
        reply_on=SendVoicePreset(
            preset(ALIEN, 48000), preset(ALIEN, 48000), lane="voice.preset"
        ),
    )
    assert unknown == Outcome(before, rejected=Rejected("voice.no_effect", name="nope"))
    assert unfit == Outcome(
        State().put(replace(voice, asked="locutor")),
        reply_on=SendVoicePreset(
            b"", preset(UNFIT_AT_16000, 48000), lane="voice.preset"
        ),
    )
