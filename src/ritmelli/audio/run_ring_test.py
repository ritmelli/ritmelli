import pytest

from ritmelli.audio import run
from ritmelli.audio.core.meters import Headroom, Laps
from ritmelli.audio.effects import (
    FilterReaderBack,
    FilterReaderLost,
    MicRateChanged,
    MuteVoice,
    SendTestTone,
    SendVoicePreset,
    ToneSent,
    VoiceByAppFailed,
    VoicePresetTaken,
)
from ritmelli.audio.lap_test import Fake, Opener, no_dll
from ritmelli.audio.messages import (
    RATE,
    ChainFailed,
    MicRate,
    Preset,
    PresetTaken,
    ReadersChanged,
)
from ritmelli.audio.ring import Lap
from ritmelli.audio.run_deck_cases_test import STEP, Bench
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached


class LapBench(Bench):
    def __init__(self) -> None:
        super().__init__()
        parts, self.ring, self.top = self.parts, Fake(), 0.0
        self.ring.lost = True
        self.lap = Lap(
            Opener(self.ring),
            parts.mixer,
            parts.levels,
            Laps(200),
            Headroom(RATE),
            parts.outbox,
            lambda: "silent",
            no_dll,
        )

    def run_lap(self) -> None:
        self.lap.run(self.top)
        self.top += STEP
        while self.parts.outbox:
            run.on_event(self.parts.outbox.popleft())


def test_a_preset_goes_to_the_sound_and_only_the_newest_comes_back_taken() -> None:
    sound, posted = attached()
    run.on_event(PresetTaken(token=9, error=0, by_app="none"))
    old, new = SendVoicePreset(b"\x01", b"\x02"), SendVoicePreset(b"", b"")
    run.send_voice_preset(old, posted.append)
    run.send_voice_preset(new, posted.append)
    run.on_event(PresetTaken(token=1, error=0, by_app="none"))
    run.on_event(PresetTaken(token=2, error=3, by_app="missing"))
    assert sound.calls == [Preset(1, b"\x01", b"\x02"), Preset(2, b"", b"")]
    (event,) = posted
    assert isinstance(event, VoicePresetTaken)
    assert (event.of, event.error, event.by_app) == (new, 3, "missing")


def test_the_mic_rate_comes_back_as_mic_rate_changed() -> None:
    _, posted = attached()
    run.on_event(MicRate(hz=44100))
    assert posted == [MicRateChanged(hz=44100)]


def test_the_filter_reader_is_lost_at_0_readers_and_back_past_0() -> None:
    _, posted = attached()
    for count in (1, 2, 1, 0):
        run.on_event(ReadersChanged(count=count))
    assert posted == [FilterReaderBack(), FilterReaderLost()]


def test_a_chain_that_failed_goes_to_the_log_and_comes_back_as_voice_by_app_failed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, posted = attached()
    run.on_event(ChainFailed())
    assert posted == [VoiceByAppFailed()]
    assert capsys.readouterr().err == (
        "voice effect off: voz.dll gave a non-finite sample\n"
    )


def test_a_test_tone_says_how_many_filters_read_the_ring_in_the_lap_it_began() -> None:
    bench, beeps = LapBench(), [SendTestTone() for _ in range(6)]
    ring, posted = bench.ring, bench.posted
    bench.run_lap()
    ring.owners = (5,)
    run.send_test_tone(beeps[0], posted.append)
    assert posted == []
    bench.run_lap()
    run.send_test_tone(beeps[1], posted.append)
    ring.owners = ()
    bench.run_lap()
    ring.owners = (5, 6)
    run.send_test_tone(beeps[2], posted.append)
    run.send_test_tone(beeps[3], posted.append)
    bench.run_lap()
    run.send_test_tone(beeps[4], posted.append)
    run.mute_voice(MuteVoice(True), posted.append)
    run.send_test_tone(beeps[5], posted.append)
    bench.run_lap()
    told = [event for event in posted if isinstance(event, ToneSent)]
    assert [event.readers for event in told] == [1, 0, 2, 2, 2, 2]
    assert [id(event.of) for event in told] == [id(beep) for beep in beeps]
