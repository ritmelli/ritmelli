from ritmelli.audio.effects import DrawWaveform, WaveformFailed
from ritmelli.features.playback.on_waveform_failed import waveform_failed
from ritmelli.kernel import Outcome, Rejected, State


def test_a_failed_waveform_refuses_with_its_reason() -> None:
    failed = WaveformFailed(DrawWaveform("https://a"), "stopped")
    refused = Rejected("playback.no_waveform", detail="stopped")
    assert waveform_failed(State(), failed) == Outcome(State(), rejected=refused)
