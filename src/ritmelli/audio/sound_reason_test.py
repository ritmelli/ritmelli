from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli.audio import messages
from ritmelli.audio.a_to_b_test import (
    Gate,
    Polls,
    Told,
    manual_playback,
    next_track,
    rigged,
    started,
)
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed, Feeder, Kept, OpenDecoder
from ritmelli.audio.feeder_test import Tape, music
from ritmelli.audio.growing import Growing
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound_journal_test import planned
from ritmelli.audio.sound_transition_test import bending
from ritmelli.audio.transition.planner import VOLUME, Planned, plan

type Records = list[dict[str, Any]]

TITLE = "C:\\Users\\fulano\\Music\\Nome Secreto.m4a"
LINK = "https://youtu.be/dQw4w9WgXcQ"


def named(tapes: dict[str, Tape]) -> OpenDecoder:
    return lambda stream, _: tapes[stream]


def reasons(recorded: Records, *faults: str) -> list[tuple[str, dict[str, float]]]:
    told = [each for each in recorded if each["kind"] == "reason"]
    others = [each.get("where") for each in recorded if each["kind"] != "reason"]
    assert others == [*faults]
    return [(each["code"], each["numbers"]) for each in told]


def test_a_plan_tells_why_it_gave_up_or_left_the_beat_and_nothing_on_the_beat(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records
) -> None:
    advance = manual_playback(monkeypatch)
    monkeypatch.setattr("ritmelli.audio.sound.NEXT_AHEAD", 1250)
    told, a = Told(), Tape(music(*[0.25] * 2000), None)
    short, long, on_beat = (
        Tape(music(*[0.25] * count), None) for count in (10, 1300, 100)
    )
    tapes = {"a.webm": a, TITLE: short, "c.webm": long, LINK: on_beat}
    with rigged(text, told, named(tapes), advance=advance) as (sound, _):
        sound.prepare(next_track(2, TITLE), (None, None), told)
        assert told.wait(Plan)
        sound.prepare(next_track(3, "c.webm"), (None, None), told)
        assert told.wait(Planned)
        bending(monkeypatch, 300, lambda: None)
        sound.prepare(next_track(4, LINK), (None, None), told)
        assert [each.plan.beat for each in told.wait(Planned, 2)] == [False, True]
    part = {"ready_whole": False, "ready_seconds": 12.5, "near_end": False}
    assert reasons(recorded) == [
        ("transition.short_start", {"ready_whole": True, "near_end": False}),
        ("transition.no_beat_unsteady_end", part),
    ]


def test_a_plan_armed_after_the_end_is_too_late_and_a_cancelled_one_is_not(
    text: str, recorded: Records
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 400), None)
    b, c = (Tape(music(*[0.25] * 100), None) for _ in range(2))
    tapes = {"a.webm": a, "b.webm": b, TITLE: c}
    with rigged(text, told, named(tapes)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        [first] = told.wait(Planned)
        sound.arm(started(first, 2))
        sound.drop()
        assert told.wait(messages.SpliceDone)
        sound.prepare(next_track(3, TITLE), (None, None), told)
        [_, late] = told.wait(Planned, 2)
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.Ended)
        sound.arm(started(late, 3))
        c.closed.wait()
    no_beat = ("transition.no_beat_short_end", {"ready_whole": True, "near_end": True})
    assert reasons(recorded) == [no_beat, no_beat, ("transition.too_late", {})]


def wait_for_kept(
    monkeypatch: pytest.MonkeyPatch, ready: Callable[[Kept], bool]
) -> None:
    kept, seen = Feeder.kept, SimpleQueue[None]()

    def observed(feeder: Feeder) -> Kept | None:
        reading = kept(feeder)
        if reading is not None and ready(reading):
            seen.put(None)
        return reading

    with monkeypatch.context() as patch:
        patch.setattr(Feeder, "kept", observed)
        seen.get()


def test_a_track_that_ends_before_the_next_is_ready_tells_how_much_of_it_was(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 400), None)
    polls, b = Polls(monkeypatch, told), Tape(music(*[0.25] * 100), None)
    slow = Gate(music(*[0.25] * 500), 500)
    tapes = {"a.webm": a, "b.webm": b, TITLE: slow}
    with rigged(text, told, named(tapes)) as (sound, _):
        polls.rested(1)
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        assert told.wait(Planned)
        polls.rested(2)
        sound.drop()
        sound.prepare(next_track(3, TITLE), (None, None), told)
        wait_for_kept(monkeypatch, lambda k: k.generation == 3 and len(k.blocks) == 500)
        assert polls.quiet()
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.Ended)
        sound.drop()
        assert polls.rested(3)
        sound.prepare(next_track(4, "gone.webm"), (None, None), told)
        assert polls.quiet()
        with polls:
            polls.wait_for(
                lambda: any(each.get("where") == "feeder.open" for each in recorded)
            )
        sound.drop()
        assert polls.rested(4)
        sound.prepare(next_track(5, "gone.webm"), (None, None), told)
        assert polls.quiet()
    [_, *ends] = reasons(recorded, "feeder.open")
    assert ends == [
        ("transition.next_not_ready", {"ready_whole": False, "ready_seconds": seconds})
        for seconds in (5.0, 0.0)
    ]


def test_a_dropped_plan_or_a_skip_with_the_track_still_on_or_no_track_tells_nothing(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 3000), None)
    polls, frozen = Polls(monkeypatch, told), Gate(music(*[0.25] * 400), 50)
    b, c, d = Tape(music(0.25), None), Gate(music(0.25), 1), Tape(music(0.25), None)
    tapes = {"a.webm": a, "b.webm": b, TITLE: c, "frozen.webm": frozen, LINK: d}
    tapes["stuck.webm"] = Gate(music(0.25), 0)
    with rigged(text, told, named(tapes)) as (sound, _):

        def skipped(times: int) -> bool:
            sound.drop()
            return polls.rested(times)

        def dropped(*_: object) -> Plan:
            sound.drop()
            return replace(VOLUME, reason="no_end")

        monkeypatch.setattr("ritmelli.audio.sound.plan", dropped)
        polls.rested(1)
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        assert polls.rested(2)
        sound.prepare(next_track(3, TITLE), (None, None), told)
        assert polls.quiet() and skipped(3)
        sound.feed(0, Feed(4, "frozen.webm", 60.0, False, False))
        sound.send(messages.Load(3, 0, 4, 60.0))
        assert told.wait(messages.Starved)
        sound.prepare(next_track(5, LINK), (None, None), told)
        assert polls.quiet() and frozen.allow(100)
        assert told.wait(messages.Starved, 2)[1:] and polls.quiet() and skipped(4)
        sound.halt(0)
        sound.send(messages.Unload(4, 0))
        sound.send(messages.Hold(5, 0))
        assert told.wait(messages.Held, 2)[1:]
        sound.prepare(next_track(6, "stuck.webm"), (None, None), told)
        assert polls.quiet() and skipped(5)
    assert recorded == []


def test_a_next_track_read_whole_tells_no_seconds_which_would_be_its_duration(
    text: str, monkeypatch: pytest.MonkeyPatch, recorded: Records
) -> None:
    told, broken = Told(), Growing("broken.webm")
    error = OSError("the download failed during playback")
    a = Gate(music(*[0.25] * 50), 50, error)
    polls, b = Polls(monkeypatch, told), Gate(music(*[0.25] * 100), 101)
    tapes = {"a.webm": Tape(music(0.25), None), broken: a, TITLE: b}
    with rigged(text, told, named(tapes)) as (sound, _):
        sound.feed(0, Feed(3, broken, 60.0, False, False))
        sound.send(messages.Load(3, 0, 3, 60.0))
        with told.changed:
            told.changed.wait_for(
                lambda: any(each.token == 3 for each in told.of(messages.Started))
            )
        a.allow(51)
        assert told.wait(messages.Ended) and a.closed.wait(1)
        sound.halt(0)
        polls.rested(1)
        sound.prepare(next_track(4, TITLE), (None, None), told)
        wait_for_kept(monkeypatch, lambda k: k.generation == 4 and k.ended)
        assert polls.quiet()
        sound.send(messages.Load(5, 0, 5, 0.0))
        sound.send(messages.Hold(6, 0))
        assert told.wait(messages.Held, 2)[1:]
        sound.drop()
        assert polls.rested(2)
    whole = [("transition.next_not_ready", {"ready_whole": True})]
    assert reasons(recorded, "feeder.read") == whole


def raising(error: Exception) -> Callable[..., Planned | Plan]:
    def raises(*_: object) -> Planned | Plan:
        raise error

    return raises


def test_each_error_of_the_planner_is_a_fault_with_nothing_of_its_text(
    text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: Records
) -> None:
    plans = [plan, raising(LookupError(TITLE))]

    def next_plan(*given: Any) -> Planned | Plan:
        return plans.pop(0)(*given)

    on_beat, line = raising(ArithmeticError(TITLE)), raising(ValueError(LINK))
    monkeypatch.setattr("ritmelli.audio.transition.planner.on_beat", on_beat)
    monkeypatch.setattr("ritmelli.audio.sound.line", line)
    monkeypatch.setattr("ritmelli.audio.sound.plan", next_plan)
    planned(text, tmp_path, *(music(*[0.25] * 400) for _ in range(2)))
    told = [
        (each["where"], each["fault"]["type"]) if "fault" in each else each["code"]
        for each in recorded
    ]
    assert told == [
        ("planner", "ArithmeticError"),
        "transition.no_beat_failed",
        ("planner", "ValueError"),
        ("planner", "LookupError"),
        "transition.failed",
    ]
    secrets = ("Nome Secreto", "fulano", "dQw4w9WgXcQ")
    assert not [secret for secret in secrets if secret in str(recorded)]
