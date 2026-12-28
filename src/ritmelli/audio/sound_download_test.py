import pytest

from ritmelli.audio import a_to_b_test, messages, tuning
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_reason_test import Records, named
from ritmelli.audio.transition.planner import Planned


@pytest.mark.parametrize(
    ("start", "n"), [(145, 1999), (145, 2000), (134, 3100), (59, 3100), (70, 2000)]
)
def test_a_failed_download_hands_over_at_the_cutoff_or_after_save(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records, start: int, n: int
) -> None:
    class Seen(Sound):
        def retry(self, seconds: float) -> None:
            assert self._feeders[0].kept() is None
            monkeypatch.setattr(Deck, "switch", switching)
            tapes["https://r"] = Tape(music(0.25), None)
            self.feed(0, Feed(5, "https://r", seconds, False, False))
            self.send(messages.Load(5, 0, 5, seconds))
            advance(1)
            self.drop()
            assert polls.rested(2)

    advance = a_to_b_test.manual_playback(monkeypatch)
    monkeypatch.setattr("ritmelli.audio.sound.STREAM_AHEAD", tuning.STREAM_AHEAD)
    told, ready = Told(), int(tuning.NEXT_AHEAD)
    polls, a = Polls(monkeypatch, told), Tape(music(*[0.25] * n), OSError())
    b, switch = Gate(music(*[0.25] * ready), 0), Deck.switch
    tapes = {"a.webm": Tape(music(0.25), None), "part": a, "b": b}

    def switching(deck: Deck, generation: int, seconds: float) -> None:
        switch(deck, generation, seconds)
        assert polls.quiet()

    with rigged(text, told, named(tapes), advance=advance, engine=Seen) as (sound, _):
        feed = Feed(3, Growing("part"), start, False, False, retry_before=165)
        sound.feed(0, feed)
        sound.send(messages.Load(3, 0, 3, start))
        advance(1)
        sound.prepare(next_track(4, "b"), (None, None), told)
        end, saved = start + n / 100, start == 59
        if saved:
            with polls:
                assert polls.wait_for(lambda: bool(recorded), 1)
            assert recorded[0]["where"] == "feeder.read"
            assert polls.quiet() and not a.closed.is_set()
            sound.swap(0, feed.saved("saved.webm"), 168)
        assert b.allow(ready)
        if not saved and end < 165:
            assert isinstance(sound, Seen) and a.closed.wait(1) and polls.quiet()
            advance(n + 1)
            [ended] = told.wait(messages.Ended)
            assert ended.seconds == end and not told.of(Planned)
            sound.retry(ended.seconds)
        else:
            [planned] = told.wait(Planned)
            assert planned.file_end == end
            sound.arm(a_to_b_test.started(planned, 4))
            advance(n - 150)
            assert a.closed.wait(1)
            advance(150)
            [handed] = told.wait(messages.HandedOver)
            assert handed.out_seconds == end - 0.25 and not told.of(messages.Ended)
    assert all(event.get("code") != "transition.next_not_ready" for event in recorded)
