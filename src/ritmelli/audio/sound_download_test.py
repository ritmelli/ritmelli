from pytest import MonkeyPatch, mark

from ritmelli.audio import a_to_b_test, messages, tuning
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_reason_test import Records, named
from ritmelli.audio.transition.planner import Planned

FULL = int(tuning.NEXT_AHEAD)
CUTOFF = [(145, 1999, FULL), (145, 2000, FULL), (134, 3100, FULL)]
EARLY = [(70, 2000, FULL), (59, 3100, FULL), (59, 3100, 50)]


@mark.parametrize("at,n,ready", [*CUTOFF, *EARLY])
def test_a_failed_download_hands_over_at_the_cutoff_or_after_save(
    text: str, monkeypatch: MonkeyPatch, recorded: Records, at: int, n: int, ready: int
) -> None:
    advance = a_to_b_test.manual_playback(monkeypatch)
    monkeypatch.setattr("ritmelli.audio.sound.STREAM_AHEAD", tuning.STREAM_AHEAD)
    told, switch = Told(), Deck.switch
    polls, a = Polls(monkeypatch, told), Gate(music(*[0.25] * n), 0)
    monkeypatch.setattr(a, "_error", OSError())
    b, old = Gate(music(*[0.25] * FULL), 0), Tape(music(0.25, 0.25), None)
    tapes = {"a.webm": Tape(music(0.25), None), "old": old, "part": a, "b": b}
    end, saved = at + n / 100, at == 59

    def switching(deck: Deck, generation: int, seconds: float) -> None:
        switch(deck, generation, seconds)
        assert polls.quiet()

    class Seen(Sound):
        def load(self, feed: Feed) -> None:
            self.feed(0, feed)
            self.send(messages.Load(feed.generation, 0, feed.generation, feed.seconds))
            advance(1)

        def fail_download(self) -> Feeder:
            if at == 70:
                first = Feed(2, Growing("old"), 60, False, False)
                self.load(first)
                assert old.closed.wait(1)
                advance(1)
                self.swap(0, first.saved("first.webm"), 168)
            feed = Feed(3, Growing("part"), at, False, False, retry_before=165)
            self.load(feed)
            self.prepare(next_track(4, "b"), (None, None), told)
            assert polls.quiet() and a.allow(n)
            kept = (out := self._feeders[0]).kept()
            assert kept and kept.generation == 3 and kept.blocks and a.allow(n + 1)
            if saved:
                with polls:
                    assert polls.wait_for(lambda: out.kept() is None, 1)
                assert polls.quiet() and not a.closed.is_set()
                advance(1)
                self.swap(0, feed.saved("saved.webm"), 168)
            assert b.allow(ready)
            return out

    with rigged(text, told, named(tapes), advance=advance, engine=Seen) as (sound, _):
        assert isinstance(sound, Seen)
        out = sound.fail_download()
        handover = end == 165 or (saved and ready == FULL)
        if handover:
            [planned] = told.wait(Planned)
            assert planned.file_end == end
            sound.arm(a_to_b_test.started(planned, 4))
        else:
            assert polls.quiet()
        advance(n - 150)
        assert a.closed.wait(1) and recorded[0]["where"] == "feeder.read"
        advance(151)
        if handover:
            [handed] = told.wait(messages.HandedOver)
            assert handed.out_seconds == end - 0.25 and not told.of(messages.Ended)
        else:
            [ended] = told.wait(messages.Ended)
            assert ended.seconds == end and not told.of(Planned)
            if not saved:
                assert out.kept() is None
                monkeypatch.setattr(Deck, "switch", switching)
                tapes["https://r"] = Tape(music(0.25), None)
                sound.load(Feed(5, "https://r", end, False, False))
            sound.drop()
            assert polls.rested(2)
    late = [e for e in recorded if e.get("code") == "transition.next_not_ready"]
    assert [e["numbers"]["ready_seconds"] for e in late] == [0.5] * (ready == 50)
