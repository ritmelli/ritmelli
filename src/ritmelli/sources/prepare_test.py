from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio, ResolveFailed
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_child_that_cannot_start
from ritmelli.sources.run_similar_test import HEAD
from ritmelli.sources.skip_pending_test import REQUESTED, stopped
from ritmelli.sources.skip_test import CHOSEN, delayed, finish
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache, prepared

NOW = Track("youtube:aaaaaaaaaaa", "Now", 300.0)
PLAYING = State().put(PlaybackState(NOW, "playing"))
WAITING = PLAYING.put(TransitionState(stage="waiting"))
FIRST = WAITING.put(QueueState(items=(HEAD,)))
EARLY = PrepareAudio(HEAD.ref, NOW.ref)


def test_a_skip_and_a_transition_share_the_early_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, FIRST)
    run.prepare_audio(EARLY, keeper.post)
    run.prepare_audio(EARLY, keeper.post)
    [call] = calls
    assert call[1]["target"] == HEAD.ref[8:] and call[2] == standby.PREPARE
    file = finish(call)
    for request in (NEXT, DECK):
        audio = prepared(request)
        assert audio and audio.stream == str(file)
    assert len(calls) == 1 and keeper.posted == []


def test_only_the_current_recommendation_is_prepared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    other = replace(HEAD, qid="q2", ref="youtube:bbbbbbbbbbb")
    changed = FIRST.put(QueueState(items=(other, HEAD)))
    run.prepare_audio(EARLY, lambda _: None)
    for state in (
        WAITING,
        changed,
        FIRST.put(TransitionState()),
        FIRST.put(PlaybackState()),
    ):
        run.prepare_audio(EARLY, Recording(discover(ritmelli.features), {}, state).post)
    assert not calls


def test_failed_preparation_does_not_take_the_next_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, FIRST)
    run.prepare_audio(EARLY, keeper.post)
    calls[0][-1](children.SourceFailed("403"))
    run.prepare_audio(EARLY, keeper.post)
    assert len(calls) == 2
    finish(calls[1])


def test_a_launch_failure_leaves_no_reply_or_stale_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    empty_cache(monkeypatch)
    plant_child_that_cannot_start(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, FIRST)
    run.prepare_audio(EARLY, keeper.post)
    assert "OSError" in capsys.readouterr().err
    assert not keeper.posted and not standby.kept


def test_a_song_asked_again_fails_with_the_download_that_still_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, REQUESTED)
    assert not standby.audio(CHOSEN, HEAD.ref[8:], stopped) and not calls
    assert not standby.audio(CHOSEN, HEAD.ref[8:], stopped, start=lambda: None)

    def fail(futures: list[Future[Any]], timeout: float) -> Any:
        calls[0][-1](children.SourceFailed("silent"))
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", fail)
    run.resolve(CHOSEN, keeper.post)
    assert keeper.posted == [ResolveFailed(CHOSEN, "403")] and len(calls) == 1
    assert not Path(calls[0][1]["folder"]).exists()
    assert "backup: SourceFailed preparing abcdefghijk" in capsys.readouterr().err


def test_a_chosen_song_and_its_recommendation_share_no_failed_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    for requests in ((DECK,), (CHOSEN, DECK), (DECK,)):
        for request in requests:
            assert not standby.audio(request, HEAD.ref[8:], stopped, start=lambda: None)
        calls[-1][-1](children.SourceFailed("403"))
    folders = [Path(call[1]["folder"]) for call in calls]
    assert [folder.exists() for folder in folders] == [False, False, True]
    assert not standby.audio(CHOSEN, HEAD.ref[8:], stopped, start=lambda: None)
    standby.kept.clear()
    standby.prepare(EARLY, lambda: True)
    with patch.object(standby, "lock") as guard:
        calls[-2][-1](children.SourceFailed("late"))
    assert HEAD.ref in standby.kept and guard.__enter__.called
