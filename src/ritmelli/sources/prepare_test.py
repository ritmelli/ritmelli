from collections.abc import Callable, Generator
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


def test_a_live_stream_is_left_to_its_address_and_tells_no_defect(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(EARLY, lambda: True)
    assert "endless" not in calls[0][1]
    calls[0][-1]({"endless": True})
    assert not standby.kept and not Path(calls[0][1]["folder"]).exists()

    def stream() -> Resolved:
        calls[1][-1]({"endless": True})
        return PLAYED

    hit = standby.audio(OTHER, OTHER.ref[8:], lambda: None, stream, retrying=False)
    assert hit == PLAYED
    assert recorded == []


def reading(hit: Resolved | None) -> Generator[bytes]:
    assert hit and isinstance(hit.stream, growing.Growing)
    blocks = hit.stream.blocks(Event())
    assert next(blocks) == b"part"
    return blocks


class Clock:
    now = 0.0

    def ends(self, left: Callable[[], float]) -> float:
        kept = self.now
        while (seconds := left()) > 0:
            self.now += seconds
        end, self.now = self.now, kept
        return end

    def between_polls(self, left: Callable[[], float], hit: Resolved | None) -> None:
        assert self.ends(left) == standby.WAIT and left() == standby.RECHECK
        blocks = reading(hit)
        self.now = closed = standby.WAIT - 0.005
        blocks.close()
        self.now = standby.WAIT
        assert self.ends(left) == closed + standby.SEEK


def test_two_downloads_extend_independently(monkeypatch: pytest.MonkeyPatch) -> None:
    clock, calls = Clock(), delayed(monkeypatch)
    monkeypatch.setattr(children, "clock", lambda: clock.now)
    monkeypatch.setattr(growing, "monotonic", children.clock)
    standby.prepare(EARLY, lambda: True)
    assert standby.audio(
        OTHER, "bbbbbbbbbbb", lambda: None, lambda: PLAYED, retrying=False
    )
    (_, _, first, piece, _), (_, _, second, later, _) = calls
    assert second() == standby.RECHECK and clock.ends(first) == standby.PREPARE
    clock.now = standby.WAIT - standby.RECHECK
    for _, request, _, progress, _ in calls:
        (Path(request["folder"]) / f"{request['target']}.webm").write_bytes(b"part")
        progress(0.0)
    hit, refused = prepared(DECK), prepared(replace(OTHER, stream_error="403"))
    clock.between_polls(second, refused)
    reads, other = reading(hit), reading(refused)
    assert clock.ends(first) == standby.PREPARE
    while True:
        piece(0.0)
        frozen, clock.now = clock.now + FREEZE_S, clock.now + 1.25
        later(0.0)
        if clock.now >= 2 * standby.PREPARE:
            break
        clock.now += 2.125
        assert first() > 0 and second() > 0
    assert (clock.ends(first), clock.ends(second)) == (frozen, clock.now + FREEZE_S)
    other.close()
    assert (clock.ends(first), clock.ends(second)) == (frozen, clock.now + standby.SEEK)
    for closed in (0.625, FREEZE_S - 0.625):
        piece(0.0)
        sent, clock.now = clock.now, clock.now + closed
        assert first() == standby.RECHECK
        reads.close()
        assert clock.ends(first) == sent + min(closed + standby.SEEK, FREEZE_S)
        clock.now = sent + min(closed + EXIT_S + 0.5, FREEZE_S - 0.125)
        reads = reading(hit)
        assert clock.ends(first) == sent + FREEZE_S
    reads.close()
    clock.now += FREEZE_S / 2
    piece(0.0)
    assert first() <= 0
