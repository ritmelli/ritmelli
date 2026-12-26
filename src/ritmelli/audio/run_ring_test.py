from collections.abc import Callable

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import run
from ritmelli.audio.core.meters import Headroom, Laps
from ritmelli.audio.device import Nothing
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
    MonitorMusic,
    Preset,
    PresetTaken,
    ReadersChanged,
)
from ritmelli.audio.ring import Lap
from ritmelli.audio.run_deck_cases_test import STEP, Bench
from ritmelli.audio.run_test import attached
from ritmelli.audio.run_test import detached as detached


class Unplugged(Nothing):
    def headphones(self, block: NDArray[np.float32]) -> None:
        raise OSError("the device is gone")


class LapBench(Bench):
    def __init__(self) -> None:
        super().__init__()
        parts, self.ring, self.top = self.parts, Fake(), 0.0
        self.ring.lost, self.ring.after = True, self.after
        self.calls_of_lap: list[str] = []
        self.then: dict[str, Callable[[], None]] = {}
        self.lap = Lap(
            Opener(self.ring, self.ring, self.ring),
            parts.mixer,
            parts.levels,
            Laps(200),
            Headroom(RATE),
            parts.outbox,
            lambda: "silent",
            no_dll,
        )

    def after(self, call: str) -> None:
        self.calls_of_lap.append(call)
        nth = f"{call} {self.calls_of_lap.count(call)}"
        if (change := self.then.pop(nth, None)) is not None:
            change()

    def run_lap(self) -> None:
        self.calls_of_lap = []
        self.lap.run(self.top)
        self.top += STEP
        while self.parts.outbox:
            run.on_event(self.parts.outbox.popleft())

    def told(self) -> list[tuple[int, int]]:
        tones = [event for event in self.posted if isinstance(event, ToneSent)]
        return [(id(event.of), event.readers) for event in tones]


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


def test_a_test_tone_says_how_many_filters_read_the_ring_once_it_was_taken() -> None:
    bench, beeps = LapBench(), [SendTestTone() for _ in range(8)]
    ring, posted = bench.ring, bench.posted

    def ask_then(index: int, *owners: int) -> None:
        run.send_test_tone(beeps[index], posted.append)
        ring.owners = owners

    bench.run_lap()
    ask_then(0, 5)
    assert posted == []
    bench.run_lap()
    ask_then(1)
    bench.then = {"readers 2": lambda: ask_then(2, 5)}
    bench.top += STEP
    bench.run_lap()
    joined = bench.calls_of_lap
    bench.then = {"write 1": lambda: ask_then(3)}
    bench.run_lap()
    left = bench.calls_of_lap
    ask_then(4, 5, 6)
    ask_then(5, 5, 6)
    bench.run_lap()
    ask_then(6, 5, 6)
    run.mute_voice(MuteVoice(True), posted.append)
    ask_then(7, 5, 6)
    bench.run_lap()
    counts = [1, 0, 1, 0, 2, 2, 2, 2]
    assert bench.told() == [*zip(map(id, beeps), counts, strict=True)]
    assert joined == ["readers", "readers", "readers"]
    assert left == ["readers", "write", "write", "readers", "write"]
    assert bench.calls_of_lap == ["readers", "write", "readers", "write", "write"]


def test_a_test_tone_taken_in_a_lap_that_fails_is_answered_once_by_the_next() -> None:
    bench, beeps = LapBench(), [SendTestTone() for _ in range(3)]
    bench.ring.owners = (5,)

    def fail() -> None:
        raise OSError("the view is gone")

    run.send_test_tone(beeps[0], bench.posted.append)
    bench.then = {"write 1": fail}
    bench.run_lap()
    first = bench.told()
    bench.run_lap()
    bench.top += 1
    run.send_test_tone(beeps[1], bench.posted.append)
    bench.then = {"readers 2": fail}
    bench.run_lap()
    bench.top += 1
    bench.run_lap()
    bench.lap.port = (Unplugged(), 0)
    bench.send(MonitorMusic(True, 1.0))
    run.send_test_tone(beeps[2], bench.posted.append)
    for _ in range(3):
        bench.run_lap()
    assert (first, bench.told()) == ([], [*zip(map(id, beeps), (0, 1, 0), strict=True)])
