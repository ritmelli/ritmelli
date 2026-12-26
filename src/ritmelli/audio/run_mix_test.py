import threading
import weakref
from dataclasses import replace

from ritmelli.audio import run
from ritmelli.audio.core.mixer import Decoded
from ritmelli.audio.effects import (
    DuckMusic,
    PlayQuickSound,
    QuickSoundEnded,
    SendTestTone,
    SetMonitor,
    SetMonitorGain,
    SilenceQuickSounds,
    ToneSent,
)
from ritmelli.audio.feeder_test import music
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import DuckGame, MonitorMusic, QuickSoundPlay, Tone
from ritmelli.audio.quick_sound_test import Endless
from ritmelli.audio.run_deck_cases_test import Bench
from ritmelli.audio.run_test import NOW, attached
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Realtime, drawer
from ritmelli.kernel import Event


class QuickSoundBench(Bench):
    def quick_sound(self, token: int, stream: str, seconds: float) -> None:
        self.parts.slots[token] = Decoded(music(0.0625, 0.0625))
        self.send(QuickSoundPlay(token, token))


def test_a_quick_sound_that_ends_at_its_seconds_comes_back_with_its_tag() -> None:
    posted, ended = list[QuickSoundEnded](), threading.Event()

    def post(event: Event) -> None:
        if isinstance(event, QuickSoundEnded):
            posted.append(event)
            ended.set()

    endless = Endless()
    sound = Sound(
        lambda: None,
        no_dll,
        endless,
        drawer(),
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    run.attach(sound, post, lambda _stream, _done: lambda: None)
    asked = PlayQuickSound("a.webm", 0.051, "shelf:7")
    sound.start()
    try:
        run.play_quick_sound(asked, post)
        assert ended.wait(1)
    finally:
        sound.stop()
    assert endless.opened == {("a.webm", 0.0, True)}
    assert posted == [QuickSoundEnded(asked)] and posted[0].of is asked


def test_the_ninth_and_silence_stop_quick_sounds_with_no_quick_sound_ended() -> None:
    bench = QuickSoundBench()
    asked = [PlayQuickSound(f"{n}.webm", 15.0, f"shelf:{n}") for n in range(9)]
    held = [weakref.ref(each) for each in asked]
    for n in range(9):
        run.play_quick_sound(asked[n], bench.posted.append)
    asked.clear()
    playing = bench.turn()
    run.silence_quick_sounds(SilenceQuickSounds(), bench.posted.append)
    assert (playing, bench.turn(), bench.posted) == (0.5, 0.0, [])
    assert [ref() for ref in held] == [None] * 9


def test_a_duck_of_37_ms_lasts_1776_frames_of_the_sound() -> None:
    sound, posted = attached()
    run.duck_music(DuckMusic(6.0, 37), posted.append)
    assert (sound.calls, posted) == ([DuckGame(db=6.0, frames=1776)], [])


def test_the_test_tone_is_sent_as_a_tone_and_says_how_many_filters_read_it() -> None:
    sound, posted = attached()
    beeps = [SendTestTone() for _ in range(4)]
    meters = [None, *(replace(NOW, readers=count) for count in range(3))]
    for beep, meter in zip(beeps, meters, strict=True):
        sound.now = meter
        run.send_test_tone(beep, posted.append)
    told = [event for event in posted if isinstance(event, ToneSent)]
    assert sound.calls == [Tone()] * 4
    assert [event.readers for event in told] == [0, 0, 1, 2]
    assert told[0].of is beeps[0]


def test_the_monitor_turns_on_and_off_at_the_level_it_has() -> None:
    sound, posted = attached()
    run.set_monitor_gain(SetMonitorGain(0.5), posted.append)
    for on in (True, True, False, False):
        run.set_monitor(SetMonitor(on), posted.append)
    assert sound.calls == [
        MonitorMusic(on=False, level=0.5),
        MonitorMusic(on=True, level=0.5),
        MonitorMusic(on=True, level=0.5),
        MonitorMusic(on=False, level=0.5),
        MonitorMusic(on=False, level=0.5),
    ]


def test_the_monitor_plays_at_0_until_a_level_comes_and_stays_on() -> None:
    sound, posted = attached()
    run.set_monitor(SetMonitor(True), posted.append)
    run.set_monitor_gain(SetMonitorGain(0.2), posted.append)
    assert sound.calls == [
        MonitorMusic(on=True, level=0.0),
        MonitorMusic(on=True, level=0.2),
    ]
