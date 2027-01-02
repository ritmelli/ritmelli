from typing import Any

from pytest import MonkeyPatch, mark

from ritmelli.audio import a_to_b_test
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed, Feeder, Kept
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.loudness.meter import Loudness
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.messages import Ended, Load, Released, Started
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_reason_test import named, wait_for_kept
from ritmelli.audio.transition.planner import Planned, plan


class Heard(Sound):
    def hear(self, blocks: int) -> list[float]:
        heard: list[float] = []
        while len(heard) < blocks:
            headphones = self._mixer.render().headphones
            assert headphones is not None
            if level := float(headphones[96, 0]):
                heard.append(level)
        return heard

    def play_out(self, told: Told, ends: int) -> list[Ended]:
        while len(told.of(Ended)) < ends:
            self._mixer.render()
        return told.of(Ended)

    def start_over(self, tapes: dict[str, Tape], b: Gate) -> Gate:
        again = tapes["https://b"] = Gate(music(*[0.5] * 100, *[0.125] * 50), 0)
        self.set_repeat(1, True)
        assert b.allow(151) and again.allow(1)
        self.set_repeat(1, False)
        return again

    def kept(self) -> Kept | None:
        return self._feeders[self._mixer.on_air].kept()

    def cut(self) -> bool:
        on_air = self._mixer.loaded(self._mixer.on_air)
        return on_air is not None and on_air.cut


@mark.parametrize("before,ends,passes", ((1.5, [1.5], 1), (1.51, [], 1), (1.51, [], 2)))
def test_after_a_cut_the_next_track_plays_what_was_read_and_mixes_only_when_whole(
    text: str, monkeypatch: MonkeyPatch, before: float, ends: list[float], passes: int
) -> None:
    told, advance = Told(), a_to_b_test.manual_playback(monkeypatch)
    polls, part = Polls(monkeypatch, told), Gate(music(*[0.25] * 50), 0, OSError())
    b, c = Gate(music(*[0.5] * 100, *[0.125] * 50), 0), Tape(music(*[0.25] * 99), None)
    tapes = {"a.webm": Tape(music(0.25), None), "part": part, "https://b": b, "c": c}
    with rigged(text, told, named(tapes), advance=advance, engine=Heard) as (sound, _):
        assert isinstance(sound, Heard) and polls.rested(1)
        sound.prepare(next_track(2, "c"), (None, None), told)
        assert told.wait(Plan)
        sound.drop()
        sound.feed(0, Feed(3, Growing("part"), 60, False, False, retry_before=165))
        sound.send(Load(3, 0, 3, 60))
        advance(1)
        following = Feed(4, "https://b", 0, False, False, retry_before=before)
        sound.prepare(following, (None, None), told)
        assert polls.quiet() and not sound.play_prepared(1, 4)
        assert b.allow(100)
        wait_for_kept(monkeypatch, lambda kept: len(kept.blocks) == 100)
        assert part.allow(51) and sound.hear(50) == [0.25] * 50
        assert sound.play_out(told, 1)[0].seconds == 60.5
        assert not sound.play_prepared(1, 5) and polls.quiet()
        assert sound.play_prepared(1, 4)
        sound.send(Load(5, 1, 4, 0.0))
        sound.drop()
        advance(1)
        assert polls.rested(3) and told.wait(Released, 3)
        b = sound.start_over(tapes, b) if passes == 2 else b
        tapes["c"] = Tape(music(*[0.25] * 99), None)
        sound.prepare(next_track(6, "c"), (None, None), told)
        assert polls.quiet() and not b.closed.is_set() and b.allow(151)
        with polls:
            assert ends or polls.wait_for(lambda: sound.kept() is None, 1)
        assert told.wait(Planned) if ends else polls.quiet()
        sound.drop()
        assert sound.hear(150 * passes) == ([0.5] * 100 + [0.125] * 50) * passes
        over = [(each.token, each.seconds) for each in sound.play_out(told, 2)]
        assert sound.cut() == (not ends)
    starts = [(each.token, each.seconds) for each in told.of(Started)]
    assert starts[-2:] == [(3, 60.0), (5, 0.0)]
    assert over == [(3, 60.5), (5, 1.5)]
    assert [each.file_end for each in told.of(Planned)] == ends


@mark.parametrize("dropped", (True, False))
def test_a_plan_that_ends_once_its_track_is_on_air_leaves_it_playing(
    text: str, monkeypatch: MonkeyPatch, dropped: bool
) -> None:
    told, advance = Told(), a_to_b_test.manual_playback(monkeypatch)
    polls = Polls(monkeypatch, told)
    a, b = (Tape(music(*[0.5] * count), None) for count in (50, 300))
    tapes = {"a.webm": Tape(music(0.25), None), "https://a": a, "b": b}
    with rigged(text, told, named(tapes), advance=advance, engine=Heard) as (sound, _):
        assert isinstance(sound, Heard) and polls.rested(1)

        def meanwhile(*given: Any) -> Planned | Plan:
            assert sound.play_out(told, 1) and sound.play_prepared(1, 4)
            sound.send(Load(5, 1, 4, 0.0))
            if dropped:
                sound.drop()
            return plan(*given)

        monkeypatch.setattr("ritmelli.audio.sound.plan", meanwhile)
        sound.feed(0, Feed(3, "https://a", 0, False, False))
        sound.send(Load(3, 0, 3, 0))
        advance(1)
        sound.prepare(next_track(4, "b"), (None, None), told)
        assert polls.rested(2)
        sound.drop()
        assert sound.hear(300) == [0.5] * 300


def test_what_a_cut_stream_read_is_not_kept_from_the_moment_it_stops(
    monkeypatch: MonkeyPatch,
) -> None:
    deck, kept = Deck(250), list[Kept | None]()
    feeder = Feeder(deck, opener(Tape(tone(1.0, 0.5), OSError())), 250, 250, {})

    def measured(_: Loudness) -> None:
        kept.append(feeder.kept())

    monkeypatch.setattr(Loudness, "lufs", measured)
    deck.switch(1, 0.0)
    feeder.ask(Feed(1, "https://a", 0.0, True, False, retry_before=2.0))
    feeder.keep(1)
    feeder.run(lambda: not kept)
    assert kept == [None]
