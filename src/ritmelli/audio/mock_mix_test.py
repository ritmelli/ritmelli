from ritmelli.audio.effects import (
    DuckMusic,
    MuteVoice,
    SendTestTone,
    SetAutoLevel,
    SetMonitor,
    SetMonitorGain,
    SetVoiceMonitor,
    SetVoiceMonitorGain,
    ShareRawVoice,
    ToneSent,
)
from ritmelli.audio.mock import send_test_tone, sent
from ritmelli.kernel import Effect, Event
from ritmelli.kernel.effect import executors


def test_the_mock_keeps_each_mix_and_voice_effect_and_emits_nothing() -> None:
    mixed: list[Effect] = [
        DuckMusic(6.0, 2000),
        SetMonitor(True),
        SetMonitorGain(0.5),
        SetAutoLevel(False),
        MuteVoice(True),
        ShareRawVoice(True),
        ShareRawVoice(False),
        SetVoiceMonitor(True),
        SetVoiceMonitorGain(0.3),
    ]
    found = executors("mock", ("ritmelli.audio",))
    events: list[Event] = []
    for effect in mixed:
        found[type(effect)].run(effect, events.append)
    assert (sent[-len(mixed) :], events) == (mixed, [])


def test_the_mock_says_that_one_filter_reads_the_test_tone() -> None:
    asked = SendTestTone()
    events: list[Event] = []
    send_test_tone(asked, events.append)
    assert events == [ToneSent(asked, 1)]
