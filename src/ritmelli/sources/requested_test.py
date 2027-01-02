from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, Mock

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.prepare_test import EARLY, OTHER, PLAYED
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import delayed, finish
from ritmelli.sources.standby_test import REF

SONG = Resolve(REF, stream_error="403", lane="deck.load")
WHOLE = replace(SONG, attempt=2)
REFUSED = ResolveFailed(SONG, "403")
LINK = "youtube:https://www.youtube.com/live/abcdefghijk"
LOADING = PlaybackState(Track(LINK, "One", video=REF[8:]), "loading", backup=(SONG,))
DECK = State().put(LOADING)
REPLACED = State().put(replace(LOADING, backup=(replace(SONG),)))
SAVING = DECK.put(LibraryState(downloads=(replace(RUNNING, id=LINK),)))


def meanwhile(monkeypatch: pytest.MonkeyPatch, step: Callable[[float], object]) -> None:
    """Each turn of a wait takes its time, by a clock of its own, and then the step."""
    now = [0.0]

    def turn(futures: list[Any], timeout: float) -> SimpleNamespace:
        now[0] += timeout
        step(now[0])
        return SimpleNamespace(done=futures[0].done())

    monkeypatch.setattr(children, "clock", lambda: now[0])
    monkeypatch.setattr(standby, "wait", turn)


def first_audio(call: tuple[Any, ...]) -> None:
    (Path(call[1]["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    call[-2](0.1)


def test_a_song_starts_with_its_first_audio_and_later_plays_from_the_same_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, SAVING)
    standby.prepare(EARLY, lambda: True)
    meanwhile(monkeypatch, lambda _: first_audio(calls[0]))
    run.resolve(SONG, keeper.post)
    [playing] = keeper.posted
    assert isinstance(playing, Resolved) and isinstance(playing.stream, Growing)
    monkeypatch.setattr(children, "clock", lambda: 9e9)
    assert calls[0][2]() == standby.RECHECK
    file = finish(calls[0])
    run.resolve(SONG, keeper.post)
    again = keeper.posted[-1]
    assert isinstance(again, Resolved) and again.stream == str(file)
    assert len(calls) == 1


def test_a_song_of_a_link_that_was_cut_midway_waits_for_the_whole_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    deck = replace(LOADING, backup=(WHOLE,))
    state = State().put(deck).put(QueueState(retrying=REF, retries=1))
    keeper = Recording(discover(ritmelli.features), {}, state)
    files: list[Path] = []

    def step(now: float) -> None:
        first_audio(calls[0])
        if now > 1:
            files.append(finish(calls[0]))

    meanwhile(monkeypatch, step)
    run.resolve(WHOLE, keeper.post)
    [found] = keeper.posted
    assert isinstance(found, Resolved) and [Path(found.stream)] == files


def test_a_download_that_failed_gives_way_to_a_new_one_only_for_a_requested_song(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    turns: list[float] = []
    events: list[Event] = []
    plant_ask(monkeypatch, {"stream": STREAM})
    run.resolve(OTHER, events.append)
    calls.pop()[-1](children.SourceFailed("interrupted"))
    run.resolve(OTHER, events.append)
    assert events == [PLAYED] * 2 and not calls
    events.clear()
    meanwhile(monkeypatch, turns.append)
    run.resolve(SONG, events.append)
    assert events == [REFUSED] and turns[-1] == run.RESOLVE_TIMEOUT
    calls[0][-1](children.SourceFailed("interrupted"))
    meanwhile(monkeypatch, lambda _: finish(calls[1]))
    run.resolve(SONG, events.append)
    assert isinstance(events[-1], Resolved) and len(calls) == 2
    assert not Path(calls[0][1]["folder"]).exists()


def test_a_skip_ends_the_wait_and_the_download_goes_on_until_three_newer_ones(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, DECK)
    left = Mock(return_value=keeper.snapshot()._replace(state=State()))
    meanwhile(monkeypatch, lambda _: monkeypatch.setattr(keeper, "snapshot", left))
    run.resolve(SONG, keeper.post)
    assert keeper.posted == [REFUSED] and recorded == []
    assert children.clock() == standby.RECHECK
    for letter in "bcd":
        assert calls[0][2]() > 0
        run.resolve(replace(SONG, ref=f"youtube:{letter * 11}"), lambda _: None)
    assert [call[2]() > 0 for call in calls] == [False, True, True, True]


@pytest.mark.parametrize("after", (SAVING, REPLACED))
def test_a_save_or_a_newer_request_just_before_it_starts_leaves_no_second_download(
    monkeypatch: pytest.MonkeyPatch, after: State
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, DECK)
    meanwhile(monkeypatch, lambda _: first_audio(calls[0]))
    run.resolve(SONG, keeper.post)
    calls.pop()[-1](children.SourceFailed("interrupted"))
    now = Mock(return_value=keeper.snapshot()._replace(state=after))
    lock = MagicMock()
    lock.__enter__.side_effect = lambda: monkeypatch.setattr(keeper, "snapshot", now)
    monkeypatch.setattr(standby, "lock", lock)
    run.resolve(SONG, keeper.post)
    assert keeper.posted[1:] == [REFUSED] and calls == []
