from time import sleep
from typing import override

from pytest import MonkeyPatch, mark

from ritmelli.audio import a_to_b_test, feeder_keep_test, messages
from ritmelli.audio.a_to_b_test import Polls, Told, next_track, rigged
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound_reason_test import named
from ritmelli.audio.transition.planner import Planned


class Naps(feeder_keep_test.Polls):
    @override
    def __call__(self, seconds: float) -> None:
        super().__call__(seconds)
        sleep(seconds)


@mark.parametrize(
    "repeat,cut,error",
    [
        ("off", True, OSError()),
        ("on", True, None),
        ("on", False, None),
        ("late", True, OSError()),
    ],
)
def test_a_stream_cut_before_the_cutoff_ends_with_no_mix_and_once_repeated_mixes(
    text: str,
    monkeypatch: MonkeyPatch,
    repeat: str,
    cut: bool,
    error: OSError | None,
) -> None:
    advance, told = a_to_b_test.manual_playback(monkeypatch), Told()
    polls, naps = Polls(monkeypatch, told), Naps(monkeypatch)
    end, opened = 62 - cut / messages.RATE, list[float]()
    a, moved = Tape(music(*[0.25] * 200)[cut:], error), Tape(music(*[0.25] * 200), None)
    passes = {60: a, 0: Tape(music(*[0.25] * 400), None), 1: moved}
    others = {"a.webm": music(0.25), "b": music(*[0.25] * 100)}

    def open_decoder(stream: str, seconds: float) -> Tape:
        if stream in others:
            return Tape(others[stream], None)
        opened.append(seconds)
        return passes[int(seconds)]

    with rigged(text, told, open_decoder, advance=advance) as (sound, _):
        feed = Feed(3, "https://a", 60, False, repeat == "on", retry_before=62)
        sound.feed(0, feed)
        sound.send(messages.Load(3, 0, 3, 60))
        sound.send(messages.Loop(repeat == "on"))
        advance(1)
        assert a.closed.wait(1)
        if repeat == "late":
            sound.set_repeat(0, True)
        if repeat == "off":
            sound.prepare(next_track(4, "b"), (None, None), told)
            assert polls.quiet()
        advance(150)
        assert naps.passed(3)
        advance(51)
        if repeat != "off":
            sound.set_repeat(0, False)
            sound.feed(0, feed._replace(generation=5, seconds=1, repeat=False))
            sound.send(messages.Jump(5, 0, 5, 1))
            advance(1)
            assert moved.closed.wait(1)
            sound.prepare(next_track(4, "b"), (None, None), told)
            assert told.wait(Planned) if cut else naps.passed(6) and polls.quiet()
        ends = [end] * (repeat == "off")
        assert [e.seconds for e in told.wait(messages.Ended, len(ends))] == ends
        sound.drop()
    assert opened == ([60] if repeat == "off" else [60, 0, 1])
    assert len(told.of(Planned)) == (repeat != "off" and cut)


@mark.parametrize(
    "whole,cut,error",
    [("whole.webm", "https://b", None), (Growing("whole"), Growing("b"), OSError())],
)
def test_a_whole_file_that_ends_early_mixes_and_a_next_track_cut_as_it_waits_does_not(
    text: str, monkeypatch: MonkeyPatch, whole: str, cut: str, error: OSError | None
) -> None:
    advance, told = a_to_b_test.manual_playback(monkeypatch), Told()
    polls, a = Polls(monkeypatch, told), Tape(music(*[0.25] * 60), None)
    b, c = Tape(tone(1.5, 0.5), error), Tape(music(*[0.25] * 100), None)
    tapes = {"a.webm": Tape(music(0.25), None), whole: a, cut: b, "c": c}
    with rigged(text, told, named(tapes), advance=advance) as (sound, _):
        sound.feed(0, Feed(3, whole, 60, False, False, retry_before=165))
        sound.send(messages.Load(9, 0, 3, 60))
        following = next_track(4, cut)._replace(retry_before=165)
        advance(1)
        sound.prepare(following, (None, None), told)
        [planned] = told.plans()
        sound.arm(a_to_b_test.started(planned, 4))
        advance(planned.at_block + 30)
        assert told.wait(messages.SpliceDone) and b.closed.wait(1)
        sound.prepare(next_track(5, "c"), (None, None), told)
        assert polls.quiet()
        advance(150)
        assert told.wait(messages.Ended)[0].seconds == 1.5
        sound.drop()
    assert told.of(Planned) == [planned]
    assert [m.whole for m in told.of(messages.Measured)] == [False] * (error is None)
