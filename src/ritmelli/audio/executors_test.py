import pytest

from ritmelli.audio import effects
from ritmelli.audio import run as run
from ritmelli.kernel import Event
from ritmelli.kernel.effect import executors

RAIL_OF = {
    effects.SetMusicGain: "sound",
    effects.LoadDeck: "sound",
    effects.StopDeck: "sound",
    effects.PauseDeck: "sound",
    effects.ResumeDeck: "sound",
    effects.SeekDeck: "sound",
    effects.ReadPosition: "sound",
    effects.RepeatDeck: "sound",
    effects.SwapStream: "sound",
    effects.MarkDeck: "sound",
    effects.SendVoicePreset: "sound",
    effects.AwaitWaveform: "sound",
    effects.DrawWaveform: "sound",
    effects.PlayQuickSound: "sound",
    effects.SilenceQuickSounds: "sound",
    effects.DuckMusic: "sound",
    effects.SendTestTone: "sound",
    effects.SetMonitor: "sound",
    effects.SetMonitorGain: "sound",
    effects.SetAutoLevel: "sound",
    effects.MuteVoice: "sound",
    effects.ShareRawVoice: "sound",
    effects.SetVoiceMonitor: "sound",
    effects.SetVoiceMonitorGain: "sound",
    effects.AdoptDeck: "sound",
    effects.PrepareTransition: "sound",
    effects.ArmTransition: "sound",
    effects.DropTransition: "sound",
}
FEATURE_OF = {
    effects.DeckStarted: None,
    effects.DeckFailed: None,
    effects.DeckPaused: None,
    effects.DeckResumed: None,
    effects.DeckMoved: None,
    effects.PositionRead: None,
    effects.DeckEnded: "queue",
    effects.DeckStarved: "playback",
    effects.DeckFed: "playback",
    effects.DeckMarked: None,
    effects.VoicePresetTaken: None,
    effects.VoiceByAppFailed: "voice",
    effects.MicRateChanged: "voice",
    effects.FilterReaderLost: "devices",
    effects.FilterReaderBack: "devices",
    effects.WaveformDrawn: None,
    effects.WaveformFailed: None,
    effects.FileReleased: "library",
    effects.LoudnessMeasured: "library",
    effects.GainAimed: "playback",
    effects.QuickSoundEnded: None,
    effects.ToneSent: None,
    effects.TransitionPlanned: None,
    effects.TransitionFailed: None,
    effects.DeckHandedOver: "transition",
    effects.TransitionEnded: "transition",
    effects.TransitionMissed: None,
}


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_each_mode_runs_each_effect_of_the_sound_on_its_rail(mode: str) -> None:
    found = executors(mode, ("ritmelli.audio",))
    assert {effect: each.rail for effect, each in found.items()} == RAIL_OF


def test_each_event_of_the_sound_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.audio.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
