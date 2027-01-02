from collections.abc import Callable

import pytest

from ritmelli.audio import run
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.core.mixer_test import Parts
from ritmelli.audio.effects import MuteVoice, Plan, SetVoiceMonitor, SetVoiceMonitorGain
from ritmelli.audio.feeder import Feed
from ritmelli.audio.messages import AudioCommand, MonitorVoice, StartTransition
from ritmelli.audio.transition.planner import Planned
from ritmelli.audio.waveform import Done
from ritmelli.kernel import Event


class Wired:
    def __init__(self) -> None:
        self.parts = Parts()

    def send(self, command: AudioCommand) -> None:
        self.parts.inbox.append(command)

    def feed(self, deck: int, feed: Feed) -> None:
        raise AssertionError(feed)

    def halt(self, deck: int) -> None:
        raise AssertionError("the voice halts no feeder")

    def swap(self, deck: int, feed: Feed, before: float) -> None:
        raise AssertionError(feed)

    def set_repeat(self, deck: int, on: bool) -> None:
        raise AssertionError(on)

    def waveform(self, stream: str, done: Done, kept: bool, until: float) -> None:
        raise AssertionError(stream)

    def meter(self) -> Meter | None:
        return None

    def quick_sound(self, token: int, stream: str, seconds: float) -> None:
        raise AssertionError(stream)

    def prepare(
        self,
        feed: Feed,
        lufs: tuple[float | None, float | None],
        done: Callable[[Planned | Plan], None],
    ) -> None:
        raise AssertionError(feed)

    def arm(self, start: StartTransition) -> None:
        raise AssertionError(start)

    def play_prepared(self, deck: int, generation: int, before: float) -> bool:
        raise AssertionError(deck)

    def drop(self) -> None:
        raise AssertionError("the voice drops no transition")

    def remember(self, key: str, lufs: float) -> None:
        raise AssertionError(key)

    def measured_whole(self, key: str) -> bool:
        raise AssertionError(key)


@pytest.fixture(autouse=True)
def unattached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "_attached", None)


def wired() -> tuple[Wired, list[Event]]:
    sound, posted = Wired(), list[Event]()
    run.attach(sound, posted.append, lambda _stream, _done: lambda: None)
    return sound, posted


def test_a_mute_reaches_the_mixer_as_a_cut_voice_at_the_next_block() -> None:
    sound, posted = wired()
    muted: list[bool] = []
    for on in (False, True, True, False):
        run.mute_voice(MuteVoice(on), posted.append)
        sound.parts.mixer.render()
        muted.append(sound.parts.mixer.mute)
    assert muted == [False, True, True, False]


def test_the_voice_monitor_turns_on_and_off_at_the_level_it_has() -> None:
    sound, posted = wired()
    run.set_voice_monitor_gain(SetVoiceMonitorGain(0.5), posted.append)
    for on in (True, True, False, False):
        run.set_voice_monitor(SetVoiceMonitor(on), posted.append)
    assert list(sound.parts.inbox) == [
        MonitorVoice(on=False, level=0.5),
        MonitorVoice(on=True, level=0.5),
        MonitorVoice(on=True, level=0.5),
        MonitorVoice(on=False, level=0.5),
        MonitorVoice(on=False, level=0.5),
    ]


def test_the_voice_monitor_plays_at_0_until_a_level_comes_and_stays_on() -> None:
    sound, posted = wired()
    run.set_voice_monitor(SetVoiceMonitor(True), posted.append)
    run.set_voice_monitor_gain(SetVoiceMonitorGain(0.2), posted.append)
    assert list(sound.parts.inbox) == [
        MonitorVoice(on=True, level=0.0),
        MonitorVoice(on=True, level=0.2),
    ]
