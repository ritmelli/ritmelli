from concurrent.futures import Future, wait
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_child_that_cannot_start
from ritmelli.sources.run_similar_test import HEAD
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


@pytest.mark.parametrize(("arrives", "evicted"), ((True, True), (False, False)))
def test_a_song_asked_again_gets_one_download_after_the_silent_one_fails(
    monkeypatch: pytest.MonkeyPatch, arrives: bool, evicted: bool
) -> None:
    calls = delayed(monkeypatch)
    polls: list[float] = []
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])

    def polled(futures: list[Future[Any]], timeout: float) -> Any:
        polls.append(timeout)
        if len(polls) == 1:
            now[0] += standby.BACKUP_WAIT
        elif len(polls) == 2:
            now[0] += standby.BACKUP_WAIT - 0.1
            calls[0][-1](children.SourceFailed("silent"))
        elif len(polls) == 3:
            (Path(calls[1][1]["folder"]) / "abcdefghijk.webm").write_bytes(b"audio")
            calls[1][-2](0.1)
        elif arrives:
            finish(calls[1])
        else:
            calls[1][-1](children.SourceFailed("403"))
        return wait(futures, timeout=0)

    monkeypatch.setattr(standby, "wait", polled)
    first = standby.audio(CHOSEN, HEAD.ref[8:], lambda: None, retrying=True)
    if evicted:
        standby.evicted[HEAD.ref] = standby.kept.pop(HEAD.ref)
    again = standby.audio(CHOSEN, HEAD.ref[8:], lambda: None, retrying=True)
    assert first is None and (again is not None) == arrives and len(calls) == 2
    assert not Path(calls[0][1]["folder"]).exists()
    assert polls == pytest.approx([standby.RECHECK, standby.RECHECK, 0.1, 0.1])
