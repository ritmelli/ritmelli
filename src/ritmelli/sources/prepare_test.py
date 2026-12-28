from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

import pytest

import ritmelli.features
from ritmelli.audio import growing
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.ports.ffmpeg.tuning import EXIT_S, FREEZE_S
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import PrepareAudio, Resolved
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import plant_child_that_cannot_start
from ritmelli.sources.run_similar_test import HEAD
from ritmelli.sources.run_test import STREAM
from ritmelli.sources.skip_test import delayed, finish
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache, prepared

NOW = Track("youtube:aaaaaaaaaaa", "Now", 300.0)
PLAYING = State().put(PlaybackState(NOW, "playing"))
WAITING = PLAYING.put(TransitionState(stage="waiting"))
FIRST = WAITING.put(QueueState(items=(HEAD,)))
EARLY = PrepareAudio(HEAD.ref, NOW.ref)
OTHER = replace(DECK, ref="youtube:bbbbbbbbbbb")
PLAYED = Resolved(OTHER, STREAM)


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


def reading(hit: Resolved | None) -> Generator[bytes]:
    assert hit and isinstance(hit.stream, growing.Growing)
    blocks = hit.stream.blocks(Event())
    assert next(blocks) == b"part"
    return blocks


class Download:
    def __init__(self, call: tuple[Any, ...], now: list[float]) -> None:
        _, request, self.left, self._progress, _ = call
        self._file = Path(request["folder"]) / f"{request['target']}.webm"
        self._now = now

    def piece(self) -> float:
        self._file.write_bytes(b"part")
        self._progress(0.0)
        return self._now[0]

    def ends(self) -> float:
        [kept] = self._now
        while (seconds := self.left()) > 0:
            self._now[0] += seconds
        end, self._now[0] = self._now[0], kept
        return end

    def read_between_polls(self, hit: Resolved | None) -> None:
        assert self.ends() == standby.WAIT
        self._now[0] = standby.WAIT - standby.RECHECK
        assert self.left() == standby.RECHECK
        self._now[0] = standby.WAIT - 0.2
        blocks = reading(hit)
        self._now[0] = closed = standby.WAIT - 0.005
        blocks.close()
        self._now[0] = standby.WAIT
        assert self.ends() == closed + standby.SEEK


def test_two_downloads_extend_independently(monkeypatch: pytest.MonkeyPatch) -> None:
    now, calls = [0.0], delayed(monkeypatch)
    monkeypatch.setattr(children, "clock", lambda: now[0])
    monkeypatch.setattr(growing, "monotonic", children.clock)
    standby.prepare(EARLY, lambda: True)
    assert standby.audio(OTHER, "bbbbbbbbbbb", lambda: None, lambda: PLAYED)
    first, second = (Download(call, now) for call in calls)
    assert second.left() == standby.RECHECK and first.ends() == standby.PREPARE
    now[0] = standby.WAIT - 0.375
    first.piece()
    second.piece()
    hit, refused = prepared(DECK), prepared(replace(OTHER, stream_error="403"))
    second.read_between_polls(refused)
    reads, reads_too = reading(hit), reading(refused)
    assert first.ends() == standby.PREPARE
    while True:
        piece = first.piece()
        now[0] += 1.25
        later = second.piece()
        if later >= 2 * standby.PREPARE:
            break
        now[0] += 2.125
        assert first.left() > 0 and second.left() > 0
    assert (first.ends(), second.ends()) == (piece + FREEZE_S, later + FREEZE_S)
    reads_too.close()
    assert (first.ends(), second.ends()) == (piece + FREEZE_S, later + standby.SEEK)
    for closed in (0.625, FREEZE_S - 0.625):
        piece = first.piece()
        now[0] = piece + closed
        assert first.left() == standby.RECHECK
        reads.close()
        assert first.ends() == piece + min(closed + standby.SEEK, FREEZE_S)
        now[0] = piece + min(closed + EXIT_S + 0.5, FREEZE_S - 0.125)
        reads = reading(hit)
        assert first.ends() == piece + FREEZE_S
    reads.close()
    now[0] += FREEZE_S / 2
    first.piece()
    assert first.left() <= 0
