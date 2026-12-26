import pytest

from ritmelli.audio import run
from ritmelli.audio.effects import (
    DrawWaveform,
    SendVoicePreset,
    VoicePresetTaken,
    WaveformDrawn,
    WaveformFailed,
)
from ritmelli.audio.mock import draw_waveform, send_voice_preset
from ritmelli.kernel import Event
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors


def test_the_mock_runs_each_effect_the_sound_declares_on_its_rail() -> None:
    found = executors("mock", EFFECT_PACKAGES)
    assert (found[SendVoicePreset], found[DrawWaveform]) == (
        Executor(SendVoicePreset, "sound", send_voice_preset),
        Executor(DrawWaveform, "sound", draw_waveform),
    )


def test_the_mock_takes_each_voice_preset_with_error_0() -> None:
    sent = SendVoicePreset(b"\x01\x02", b"\x03")
    events: list[Event] = []
    send_voice_preset(sent, events.append)
    assert events == [VoicePresetTaken(of=sent, error=0, by_app="none")]


def test_the_mock_draws_an_empty_waveform_and_fails_a_broken_stream() -> None:
    one, broken = DrawWaveform("memory:mock:one"), DrawWaveform("memory:mock:broken")
    events: list[Event] = []
    draw_waveform(one, events.append)
    draw_waveform(broken, events.append)
    assert events == [
        WaveformDrawn(of=one, columns=""),
        WaveformFailed(of=broken, reason="mock stream broken"),
    ]


def test_the_real_executors_raise_until_the_sound_starts() -> None:
    events: list[Event] = []
    with pytest.raises(RuntimeError) as preset:
        run.send_voice_preset(SendVoicePreset(b"\x01", b""), events.append)
    with pytest.raises(RuntimeError) as waveform:
        run.draw_waveform(DrawWaveform("memory:mock:one"), events.append)
    assert (str(preset.value), str(waveform.value)) == (
        "the sound is not started",
        "the sound is not started",
    )
