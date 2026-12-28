from pytest import MonkeyPatch, mark

from ritmelli.audio import a_to_b_test, messages, tuning
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_reason_test import Records, named, reasons
from ritmelli.audio.transition.planner import Planned
from ritmelli.audio.transition.tuning import HARD_OVERLAP_S

UNSAVED = [(145, 1999, ""), (145, 2000, ""), (134, 3100, ""), (70, 2000, "")]
SAVED = [(59, 2000, "closed"), (59, 3100, "read"), (59.75, 3025, "drain")]
PARTIAL = (163, 200, "")


@mark.parametrize("at,n,save", [*UNSAVED, *SAVED, (59, 3100, "short"), PARTIAL])
def test_a_failed_download_hands_over_at_the_cutoff_or_after_save(
    text: str, monkeypatch: MonkeyPatch, recorded: Records, at: float, n: int, save: str
) -> None:
    advance, switch = a_to_b_test.manual_playback(monkeypatch), Deck.switch
    monkeypatch.setattr("ritmelli.audio.sound.STREAM_AHEAD", tuning.STREAM_AHEAD)
    tail = 168 if (at, n, save) == PARTIAL else BLOCK
    frames = (n - 1) * BLOCK + tail
    end, ready = at + frames / RATE, 50 if save == "short" else int(tuning.NEXT_AHEAD)
    polls, a = Polls(monkeypatch, told := Told()), Gate(music(*[0.25] * n)[:frames], 0)
    monkeypatch.setattr(a, "_error", OSError())
    b, old = Gate(music(*[0.25] * ready), 0), Tape(music(0.25, 0.25), None)
    tapes = {"a.webm": Tape(music(0.25), None), "old": old, "a": a, "b": b}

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
                self.load(first := Feed(2, Growing("old"), 60, False, False))
                assert old.closed.wait(1)
                advance(1)
                self.swap(0, first.saved("first.webm"), 168)
            self.load(feed := Feed(3, Growing("a"), at, False, False, retry_before=165))
            polls.rested(1)
            self.prepare(next_track(4, "b"), (None, None), told, feed.retry_before)
            assert polls.quiet() and a.allow(n) and a.at_end.wait(1)
            kept = (out := self._feeders[0]).kept()
            assert kept and kept.generation == 3 and kept.blocks
            if save == "read":
                self.swap(0, feed.saved("saved.webm"), 168)
            assert a.allow(n + 1)
            if save and save != "read":
                with polls:
                    assert polls.wait_for(lambda: out.kept() is None, 1)
                assert a.closed.wait(1) if save == "closed" else not a.closed.is_set()
                assert polls.quiet()
                advance(1)
                self.swap(0, feed.saved("saved.webm"), 168)
            return out

    with rigged(text, told, named(tapes), advance=advance, engine=Seen) as (sound, _):
        assert isinstance(sound, Seen)
        out, handover = sound.fail_download(), end == 165 or (at, n, save) in SAVED
        assert b.allow(ready) and (save != "short" or b.at_end.wait())
        assert handover or polls.quiet()
        if handover:
            [planned], kept = told.wait(Planned), out.kept()
            assert planned.file_end == end and kept
            assert save != "drain" or (kept.first, len(kept.blocks)) == (1, n - 1)
            sound.arm(a_to_b_test.started(planned, 4))
        advance(n - 150)
        assert a.closed.wait(1) and recorded[0]["where"] == "feeder.read"
        advance(151)
        if handover:
            [h] = told.wait(messages.HandedOver)
            assert h.out_seconds == end - HARD_OVERLAP_S and not told.of(messages.Ended)
        else:
            [ended] = told.wait(messages.Ended)
            assert ended.seconds == end and not told.of(Planned)
            if not save:
                assert out.kept() is None
                monkeypatch.setattr(Deck, "switch", switching)
                tapes["https://r"] = Tape(music(0.25), None)
                sound.load(Feed(5, "https://r", end, False, False))
            sound.drop()
            assert polls.rested(2)
    late = [e for e in recorded if e.get("code") == "transition.next_not_ready"]
    assert [e["numbers"]["ready_seconds"] for e in late] == [0.5] * (ready == 50)


@mark.parametrize("error", [None, OSError()])
def test_a_seek_past_the_end_after_a_cut_still_reports_an_unready_track(
    text: str, monkeypatch: MonkeyPatch, recorded: Records, error: OSError | None
) -> None:
    told, feed = Told(), Feed(3, Growing("part"), 60, False, False, retry_before=165)
    polls, b = Polls(monkeypatch, told), Gate(song := music(*[0.25] * 50), 50)
    part = Gate(song, 50, OSError())
    tapes = {"a.webm": Tape(music(0.25), None), "b": b, "part": part}
    with rigged(text, told, named(tapes)) as (sound, _):
        sound.feed(0, feed)
        sound.send(messages.Load(3, 0, 3, feed.seconds))
        told.wait_for_start(3)
        part.allow(51)
        assert told.wait(messages.Ended)[0].seconds == 60.5
        polls.rested(1)
        sound.prepare(next_track(4, "b"), (None, None), told, feed.retry_before)
        b.at_end.wait()
        assert polls.quiet()
        tapes[feed.stream] = Tape(music(), error)
        sound.feed(0, feed._replace(generation=5, seconds=169.95))
        sound.send(messages.Jump(5, 0, 5, 169.95))
        assert told.wait(messages.Ended, 2)[1].seconds == 169.95
        sound.drop()
        assert polls.rested(2)
    part = {"ready_whole": False, "ready_seconds": 0.5}
    assert reasons(recorded, "feeder.read") == [("transition.next_not_ready", part)]
