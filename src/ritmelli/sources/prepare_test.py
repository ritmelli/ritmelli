from dataclasses import replace

import pytest

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.state import DeckChanged, NextChanged, TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_similar_test import HEAD
from ritmelli.sources.skip_test import delayed, finish
from ritmelli.sources.standby_test import DECK, NEXT, prepared

NOW = Track("youtube:aaaaaaaaaaa", "Now", 300.0)
PLAYING = State().put(PlaybackState(NOW, "playing"))
WAITING = PLAYING.put(TransitionState(stage="waiting"))
FIRST = WAITING.put(QueueState(items=(HEAD,)))
EARLY = PrepareAudio(HEAD.ref, NOW.ref)


def test_the_first_recommendation_starts_before_the_transition_mark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = delayed(monkeypatch)
    change = deck_changed(FIRST, DeckChanged(moved=True))
    assert change.effects[-1] == EARLY
    assert next_changed(FIRST, NextChanged()).effects == (EARLY,)
    keeper = Recording(discover(ritmelli.features), {}, change.state)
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
    for other in (replace(HEAD, similar=False), replace(HEAD, ref="shelf:one")):
        state = FIRST.put(QueueState(items=(other, HEAD)))
        assert not next_changed(state, NextChanged()).effects
    for state in (WAITING, FIRST.put(TransitionState()), FIRST.put(PlaybackState())):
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
