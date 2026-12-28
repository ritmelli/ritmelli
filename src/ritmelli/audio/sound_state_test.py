from itertools import groupby
from typing import Any

import pytest

from ritmelli.audio import a_to_b_test, messages, tuning
from ritmelli.audio.a_to_b_test import Gate, Polls, Told, next_track, rigged
from ritmelli.audio.beat.downbeat_test import planted
from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Metered, Sound
from ritmelli.audio.sound_reason_test import Records, named
from ritmelli.audio.sound_test import Realtime, drawer, reading
from ritmelli.audio.transition.planner import Planned, plan


def laps(told: Told) -> list[str]:
    dry_outs = told.of(messages.DryOut)
    return [state for state, _ in groupby(dry_out.state for dry_out in dry_outs)]


def test_the_lap_tells_planning_and_overlap_and_counts_their_blocks_as_played() -> None:
    deck = Deck(2)
    mixer = Metered([deck, Deck(2)], Levels(0.85), {}, lambda: None)
    mixer.splice.write(0, music(0.5), 1.0)
    mixer.splice.seal(2, 1)
    start = messages.StartTransition(2, 0, 1, 3, 2, 0, 1.0, 0.0, 2, 2, 2)
    mixer.inbox.extend([messages.Load(1, 0, 1, 0.0), start])

    def lap() -> str:
        mixer.render()
        return mixer.state()

    loading = lap()
    deck.put(1, music(0.5))
    deck.put(1, music(0.5))
    playing = lap()
    mixer.planning = True
    planning = lap()
    mixer.planning = False
    states = [loading, playing, planning, lap(), lap()]
    told = ["loading", "playing", "planning", "overlap", "playing"]
    assert (states, mixer.blocks_played) == (told, 4)


def test_the_planner_makes_the_lap_planning_until_it_is_back_for_the_next(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, a = Told(), Gate(music(*[0.25] * 400), 100)
    polls, tape = Polls(monkeypatch, told), opener(a, Tape(music(*[0.25] * 100), None))
    sound = Sound(
        reading(text, 0)[0], no_dll, tape, drawer(), 12000, Realtime(), told, None, None
    )
    sound.start()
    try:
        sound.feed(0, Feed(1, "a.webm", 60.0, False, False))
        sound.send(messages.Load(1, 0, 1, 60.0))
        assert told.wait(messages.Starved)
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        with told.changed:
            assert told.changed.wait_for(lambda: "planning" in laps(told), 1)
        sound.send(messages.Hold(2, 0))
        assert told.wait(messages.Held) and a.allow(401) and told.wait(Planned)
        assert polls.rested(2)
        sound.send(messages.Continue(3, 0))
        assert told.wait(messages.Ended)
    finally:
        sound.stop()
    states = laps(told)
    first = states.index("planning")
    went = ["playing", "planning", "paused", "playing"]
    assert states[first - 1 : first + 3] == went


def test_the_planner_plans_with_the_downbeat_model_given_to_the_sound(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, model, heard = Told(), planted({}, {}), list[object]()

    def planned(*given: Any) -> Planned | Plan:
        heard.append(given[-1])
        return plan(*given)

    monkeypatch.setattr("ritmelli.audio.sound.plan", planned)
    a, b = Tape(music(*[0.25] * 400), None), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b)) as (sound, _):
        sound.downbeat = model
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        assert told.wait(Planned)
    assert heard == [model]


@pytest.mark.parametrize(("start", "n"), [(145, 1999), (145, 2000), (134, 3100)])
def test_a_failed_download_hands_over_only_from_the_retry_cutoff(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records, start: int, n: int
) -> None:
    class Seen(Sound):
        def released(self) -> bool:
            return self._feeders[0].kept() is None

    advance = a_to_b_test.manual_playback(monkeypatch)
    monkeypatch.setattr("ritmelli.audio.sound.STREAM_AHEAD", tuning.STREAM_AHEAD)
    told, ready = Told(), int(tuning.NEXT_AHEAD)
    polls, a = Polls(monkeypatch, told), Tape(music(*[0.25] * n), OSError())
    b, switch = Gate(music(*[0.25] * ready), ready), Deck.switch
    tapes = {"a.webm": Tape(music(0.25), None), "part": a, "b": b}

    def switching(deck: Deck, generation: int, seconds: float) -> None:
        switch(deck, generation, seconds)
        assert polls.quiet()

    with rigged(text, told, named(tapes), advance=advance, engine=Seen) as (sound, _):
        sound.feed(0, Feed(3, Growing("part"), start, False, False, retry_before=165))
        sound.send(messages.Load(3, 0, 3, start))
        advance(1)
        sound.prepare(next_track(4, "b"), (None, None), told)
        assert b.allow(ready)
        if n == 1999:
            assert a.closed.wait(1) and polls.quiet()
            advance(n + 1)
            [ended] = told.wait(messages.Ended)
            assert ended.seconds == 164.99 and not told.of(Planned)
            assert isinstance(sound, Seen) and sound.released()
            monkeypatch.setattr(Deck, "switch", switching)
            tapes["https://r"] = Tape(music(0.25), None)
            sound.feed(0, Feed(5, "https://r", ended.seconds, False, False))
            sound.send(messages.Load(5, 0, 5, ended.seconds))
            advance(1)
            sound.drop()
            assert polls.rested(2)
        else:
            [planned] = told.wait(Planned)
            assert planned.file_end == 165
            sound.arm(a_to_b_test.started(planned, 4))
            advance(n - 150)
            assert a.closed.wait(1)
            advance(150)
            assert told.wait(messages.HandedOver) and not told.of(messages.Ended)
    assert all(event.get("code") != "transition.next_not_ready" for event in recorded)
