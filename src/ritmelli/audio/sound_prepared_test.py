from pytest import MonkeyPatch

from ritmelli.audio.a_to_b_test import (
    Gate,
    Polls,
    Told,
    manual_playback,
    next_track,
    rigged,
)
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import Ended, Load, Released, Started
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_reason_test import named
from ritmelli.audio.transition.planner import Planned


class Heard(Sound):
    def held(self, polls: Polls, blocks: int) -> bool:
        def ready() -> bool:
            kept = self._feeders[1].kept()
            return kept is not None and len(kept.blocks) == blocks

        with polls:
            return polls.wait_for(ready, 1)

    def hear(self, blocks: int) -> list[float]:
        heard: list[float] = []
        while len(heard) < blocks:
            headphones = self._mixer.render().headphones
            assert headphones is not None
            if level := float(headphones[96, 0]):
                heard.append(level)
        return heard


def test_after_a_cut_the_next_track_plays_from_what_was_read_and_goes_on(
    text: str, monkeypatch: MonkeyPatch
) -> None:
    told, advance = Told(), manual_playback(monkeypatch)
    polls, part = Polls(monkeypatch, told), Gate(music(*[0.25] * 50), 0, OSError())
    b, c = Gate(music(*[0.5] * 100, *[0.125] * 50), 0), Tape(music(*[0.25] * 99), None)
    tapes = {"a.webm": Tape(music(0.25), None), "part": part, "b": b, "c": c}
    with rigged(text, told, named(tapes), advance=advance, engine=Heard) as (sound, _):
        assert isinstance(sound, Heard)
        sound.prepare(next_track(2, "c"), (None, None), told)
        assert told.wait(Plan)
        sound.drop()
        cut = Feed(3, Growing("part"), 60, False, False, retry_before=165)
        sound.feed(0, cut)
        sound.send(Load(3, 0, 3, 60))
        advance(1)
        assert not sound.play_prepared(1, 4)
        sound.prepare(next_track(4, "b"), (None, None), told)
        assert polls.quiet() and not sound.play_prepared(1, 4)
        assert b.allow(100) and sound.held(polls, 100)
        assert part.allow(51) and sound.hear(50) == [0.25] * 50
        advance(1)
        assert told.wait(Ended)[0].seconds == 60.5
        assert not sound.play_prepared(1, 5) and polls.quiet()
        assert sound.play_prepared(1, 4)
        sound.send(Load(5, 1, 4, 0.0))
        sound.drop()
        advance(1)
        assert polls.rested(3) and told.wait(Released, 3)
        assert not b.closed.is_set() and b.allow(151)
        tapes["c"] = Tape(music(*[0.25] * 99), None)
        sound.prepare(next_track(6, "c"), (None, None), told)
        assert [each.file_end for each in told.wait(Planned)] == [1.5]
        sound.drop()
        assert sound.hear(150) == [0.5] * 100 + [0.125] * 50
        advance(1)
        ends = [(each.token, each.seconds) for each in told.wait(Ended, 2)]
    starts = [(each.token, each.seconds) for each in told.of(Started)]
    assert starts[-2:] == [(3, 60.0), (5, 0.0)]
    assert ends == [(3, 60.5), (5, 1.5)]
