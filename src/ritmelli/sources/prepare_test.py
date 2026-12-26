from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Literal

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio, Resolved
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_child_that_cannot_start
from ritmelli.sources.run_similar_test import HEAD
from ritmelli.sources.skip_test import delayed, finish
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache, prepared

NOW = Track("youtube:aaaaaaaaaaa", "Now", 300.0)
PLAYING = State().put(PlaybackState(NOW, "playing"))
WAITING = PLAYING.put(TransitionState(stage="waiting"))
FIRST = WAITING.put(QueueState(items=(HEAD,)))
EARLY = PrepareAudio(HEAD.ref, NOW.ref)
PLAYS: tuple[Literal["playing", "paused"], ...] = ("playing", "paused")


def test_a_skip_and_a_transition_share_the_early_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    keeper = Recording(discover(ritmelli.features), {}, FIRST)
    run.prepare_audio(EARLY, keeper.post)
    run.prepare_audio(EARLY, keeper.post)
    [call] = calls
    assert call[1]["target"] == HEAD.ref[8:]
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


def test_a_silent_download_ends_soon_only_while_the_deck_is_dry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])
    keeper = Recording(discover(ritmelli.features), {}, FIRST)
    run.prepare_audio(EARLY, keeper.post)
    [(_, request, left, progress, _)] = calls
    (Path(request["folder"]) / f"{request['target']}.webm").write_bytes(b"part")
    progress(0.1)
    first, dry = keeper.snapshot(), PlaybackState(Track(HEAD.ref, "First"), "loading")

    def shows(deck: PlaybackState) -> None:
        snapshot = first._replace(state=State().put(deck))
        monkeypatch.setattr(keeper, "snapshot", lambda: snapshot)

    shows(dry)
    run.resolve(DECK, keeper.post)
    [hit] = keeper.posted
    assert isinstance(hit, Resolved) and isinstance(hit.stream, Growing)
    blocks = hit.stream.blocks(Event())
    assert next(blocks) == b"part"
    heard = now[0] = standby.PREPARE + standby.WAIT
    progress(0.2)
    now[0] = heard + FREEZE_S - 0.1
    assert left() > 0
    now[0] = heard + FREEZE_S
    ended: list[bool] = []
    others = (replace(dry, starting=True), *(replace(dry, status=s) for s in PLAYS))
    for deck in (dry, *others):
        shows(deck)
        ended.append(left() <= 0)
    assert ended == [True, False, False, False]
    run.resolve(DECK, lambda _: None)
    now[0] += standby.WAIT
    assert left() > 0
