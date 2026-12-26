import threading
from collections import deque
from itertools import cycle
from queue import SimpleQueue
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.voice_changer.speaker_pitch import PitchMeasure
from ritmelli.audio.voice_changer.tuning import BATCH
from ritmelli.audio.voice_changer.writer import Converting, Measuring, Writer
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.trace_test import here
from ritmelli.reports.allowlist_test import SECRETS

TICKS_PER_S = 128
READ = 375
CUSHION_FRAMES = 5760
EMPTY = np.zeros(0, np.float32)
pytestmark = pytest.mark.timeout(5)


def ramp(frames: int) -> NDArray[np.float32]:
    return np.arange(1, frames + 1, dtype=np.float32)


def late_by_a_frame(voice: NDArray[np.float32]) -> NDArray[np.float32]:
    return np.concatenate((voice[:1], voice[:-1]))


def chunks(voice: NDArray[np.float32], size: int) -> list[NDArray[np.float32]]:
    return [voice[start : start + size] for start in range(0, len(voice), size)]


class FakeVoiceTrack:
    def __init__(self, mic: list[NDArray[np.float32]], rate: int, reader: bool) -> None:
        self.chunks = deque(mic)
        self.rate = rate
        self.reader = reader
        self.ticked = threading.Condition()
        self.ticks = self.given = self.asked = self.until = self.left = 0
        self.written = self.heard = EMPTY
        self.writes: list[tuple[int, int]] = []
        self.switched: list[tuple[int, bool]] = []
        self.beats: list[int] = []
        self.at = -1

    def now(self) -> float:
        return self.ticks / TICKS_PER_S

    def parked(self) -> bool:
        return self.asked > self.given or self.until > self.ticks or self.left > 0

    def count(self, given: int = 0, asked: int = 0, left: int = 0) -> None:
        with self.ticked:
            self.given, self.asked = self.given + given, self.asked + asked
            self.left += left
            self.ticked.notify_all()

    def voice(self) -> tuple[tuple[NDArray[np.float32], ...], int]:
        with self.ticked:
            assert self.ticked.wait_for(self.parked, 2)
            self.ticks += 1
            self.ticked.notify_all()
            assert self.ticked.wait_for(self.parked, 2)
        if self.reader and self.switched and self.switched[-1][1]:
            self._read()
        chunk = self.chunks.popleft() if self.chunks else EMPTY
        return ((chunk,) if len(chunk) else ()), self.rate

    def voice_track_on(self, on: bool) -> None:
        self.switched.append((self.ticks, on))

    def voice_track_heartbeat(self) -> None:
        self.beats.append(self.ticks)

    def voice_track_write(self, samples: NDArray[np.float32]) -> int:
        self.written = np.concatenate((self.written, samples))
        self.writes.append((self.ticks, len(samples)))
        return len(samples)

    def voice_track_queued(self) -> int:
        return len(self.written) - self.at if self.at >= 0 else 0

    def _read(self) -> None:
        self.at = max(self.at, 0)
        taken = self.written[self.at : self.at + READ]
        self.at += len(taken)
        silence = np.zeros(READ - len(taken), np.float32)
        self.heard = np.concatenate((self.heard, taken, silence))


class Paced:
    def __init__(self, track: FakeVoiceTrack, takes: dict[int, int]) -> None:
        self.track = track
        self.takes = takes
        self.entered: list[int] = []
        self.in_daemon = False
        self.frozen_f0 = EMPTY
        self.shifts: list[float] = []

    def shift_to(self, semitones: float) -> None:
        self.shifts.append(semitones)

    def convert(self, batch: NDArray[np.float32]) -> NDArray[np.float32]:
        self.in_daemon = threading.current_thread().daemon
        track = self.track
        with track.ticked:
            track.until = track.ticks + self.takes.get(len(self.entered), 1)
            self.entered.append(track.ticks)
            track.ticked.notify_all()
            track.ticked.wait_for(lambda: track.left or track.ticks >= track.until, 5)
        return batch


def run(
    track: FakeVoiceTrack,
    converter: Converting,
    until: int,
    measuring: Measuring | None = None,
) -> tuple[Writer, list[str]]:
    class Todo(SimpleQueue[NDArray[np.float32] | None]):
        def put(self, *args: Any, **kwargs: Any) -> None:
            track.count(given=1)
            super().put(*args, **kwargs)

        def get(self, *args: Any, **kwargs: Any) -> NDArray[np.float32] | None:
            track.count(asked=1)
            return super().get(*args, **kwargs)

    said: list[str] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("ritmelli.audio.voice_changer.writer.SimpleQueue", Todo)
        patch.setattr("ritmelli.audio.voice_changer.writer.monotonic", track.now)
        writer = Writer(
            track,
            converter,
            measuring,
            said.append,
            lambda: lambda: track.count(left=1),
        )
        writer.run(lambda: track.ticks < until)
    with track.ticked:
        assert track.ticked.wait_for(lambda: track.left == 2, 2)
    return writer, said


def test_the_whole_cushion_plays_first_then_the_voice_in_order_and_whole() -> None:
    voice = ramp(6 * int(BATCH))
    mic = [voice[: 2 * int(BATCH)], *chunks(voice[2 * int(BATCH) :], READ)]
    track = FakeVoiceTrack(mic, 48000, reader=True)
    writer, said = run(track, Paced(track, {}), 100)
    on = track.switched[0][0]
    assert said == ["ready"]
    assert track.writes[:2] == [(on, CUSHION_FRAMES), (on + 1, int(BATCH))]
    assert track.written.dtype == np.float32
    cushion = np.zeros(CUSHION_FRAMES, np.float32)
    wanted = np.concatenate((cushion, late_by_a_frame(voice)))
    assert np.array_equal(track.heard[: len(wanted)], wanted)
    assert track.beats == list(range(on, 101))
    assert (writer.stats.batches, writer.stats.dry_outs) == (6, 2)


def test_a_microphone_at_44_1_khz_turns_into_48_khz() -> None:
    track = FakeVoiceTrack([np.zeros(1764, np.float32)] * 201, 44100, reader=False)
    converter = Paced(track, {})
    writer, _ = run(track, converter, 230)
    assert (len(converter.entered), writer.stats.mic_rate) == (100, 44100)


def test_an_error_of_the_conversion_turns_the_track_off_and_tells_its_line_and_no_text(
    recorded: Told,
) -> None:
    class Lost(Exception):
        def __str__(self) -> str:
            return f"{len(recorded)} told, {self.args[0]}"

    class Breaks(Paced):
        def convert(self, batch: NDArray[np.float32]) -> NDArray[np.float32]:
            if self.entered:
                raise Lost(" ".join(SECRETS))
            return super().convert(batch)

    track = FakeVoiceTrack(chunks(ramp(4 * int(BATCH)), READ), 48000, reader=True)
    writer, _ = run(track, Breaks(track, {}), 200)
    assert writer.error == f"Lost: 1 told, {' '.join(SECRETS)}"
    assert [on for _, on in track.switched] == [True, False]
    assert track.ticks < 3 * BATCH / READ
    [told] = recorded
    assert (told["where"], told["opens"]) == ("convert", True)
    file = {"file": "audio/voice_changer/writer_test.py"}
    assert told["fault"]["frames"][-1] == here(Breaks.convert.__code__, 2) | file
    assert not [secret for secret in SECRETS if secret in str(told)]


def test_stopping_turns_the_track_off_in_the_turn_it_comes_and_converts_no_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timings = cycle([1.0, 1.0 + 2**-11])
    monkeypatch.setattr(
        "ritmelli.audio.voice_changer.writer.perf_counter", timings.__next__
    )
    slept: list[float] = []
    monkeypatch.setattr("ritmelli.audio.voice_changer.writer.sleep", slept.append)
    track = FakeVoiceTrack(chunks(ramp(8 * int(BATCH)), READ), 48000, reader=True)
    converter = Paced(track, {1: 60})
    writer, _ = run(track, converter, 40)
    assert writer.error is None
    assert track.switched[-1] == (40, False)
    assert slept == [0.001] * 40
    assert len(converter.entered) == 2
    assert writer.stats.convert_ms_max == 1000 / 2048


class FreezesPitch(Paced):
    def convert(self, batch: NDArray[np.float32]) -> NDArray[np.float32]:
        hz = 30.0 if len(self.entered) < 16 else 110.0
        self.frozen_f0 = np.full(50, hz, np.float32)
        return super().convert(batch)


def test_measuring_writes_silence_says_each_twelfth_starts_over_then_converts() -> None:
    voice = ramp(40 * int(BATCH))
    track = FakeVoiceTrack(chunks(voice, int(BATCH)), 48000, reader=False)
    converter = FreezesPitch(track, {})
    writer, said = run(track, converter, 40, PitchMeasure(220.0))
    said_at = (1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16)
    listening = [f"listening {batch / 16:.3f}" for batch in said_at]
    measured = "measured 110.0 12.00"
    assert said == [listening[0], "ready", *listening[1:], *listening, measured]
    assert (writer.error, converter.shifts) == (None, [12.0])
    silence = np.zeros(CUSHION_FRAMES + 32 * int(BATCH), np.float32)
    voiced = late_by_a_frame(voice)[32 * int(BATCH) : 39 * int(BATCH)]
    assert np.array_equal(track.written, np.concatenate((silence, voiced)))


class HearsNoPitch:
    def add(self, f0: NDArray[np.float32]) -> float:
        return 0.0

    def done(self) -> tuple[float, float] | None:
        return 110.0, 12.0


def test_a_measure_that_hears_no_pitch_writes_silence_and_says_only_ready() -> None:
    voice = ramp(20 * int(BATCH))
    track = FakeVoiceTrack(chunks(voice, int(BATCH)), 48000, reader=False)
    writer, said = run(track, Paced(track, {}), 20, HearsNoPitch())
    assert (writer.error, said) == (None, ["ready"])
    silence = np.zeros(CUSHION_FRAMES + 19 * int(BATCH), np.float32)
    assert np.array_equal(track.written, silence)
