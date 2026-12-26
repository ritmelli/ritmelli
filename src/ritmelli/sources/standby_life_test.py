from collections.abc import Callable
from concurrent.futures import Future, wait
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.tuning import STREAM_AHEAD
from ritmelli.sources import children, standby
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_test import STREAM
from ritmelli.sources.skip_test import BACKUP, delayed, finish
from ritmelli.sources.standby_test import DECK, NEXT, REF

PLAYED = Resolved(DECK, STREAM)


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    moment = [0.0]
    monkeypatch.setattr(children, "clock", lambda: moment[0])
    return moment


def end_of(now: list[float], left: Callable[[], float]) -> float:
    while (seconds := left()) > 0:
        now[0] += seconds
    return now[0]


def growing(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    wanted: Callable[[], None],
    refused: bool = False,
) -> tuple[Growing, Callable[[], float], Callable[[float], None]]:
    calls = delayed(monkeypatch)
    if refused:
        assert standby.audio(DECK, REF[8:], wanted, lambda: PLAYED) == PLAYED
    else:
        standby.prepare(EARLY, lambda: True)
    [(_, request, left, progress, _)] = calls
    now[0] = (standby.WAIT if refused else standby.PREPARE) - 1.0
    (Path(request["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    progress(0.1)
    hit = standby.audio(BACKUP if refused else DECK, REF[8:], wanted)
    assert hit and isinstance(hit.stream, Growing)
    return hit.stream, left, progress


@pytest.mark.parametrize("refused", (False, True))
def test_a_download_the_deck_plays_from_ends_once_the_deck_closes_it_or_it_hangs(
    monkeypatch: pytest.MonkeyPatch, now: list[float], refused: bool
) -> None:
    stream, left, progress = growing(monkeypatch, now, lambda: None, refused)
    asked = now[0]
    assert end_of(now, left) == asked + standby.WAIT
    now[0], stopped = asked, Event()
    blocks = stream.blocks(stopped)
    assert next(blocks) == b"part"
    for gap in (25.0, standby.HUNG - 1.0, standby.HUNG - 1.0, standby.HUNG - 1.0):
        progress(0.2)
        now[0] += gap
        assert left() == standby.RECHECK
    progress(0.3)
    heard = now[0]
    assert left() == standby.RECHECK
    stopped.set()
    assert not list(blocks)
    assert end_of(now, left) == heard + standby.WAIT
    now[0] -= standby.RECHECK
    heard, again = now[0], stream.blocks(Event())
    assert next(again) == b"part"
    progress(0.6)
    assert end_of(now, left) == heard + standby.HUNG
    assert standby.HUNG <= STREAM_AHEAD * BLOCK / RATE


def test_a_download_ends_once_another_song_is_on_the_deck_and_nothing_reads_its_file(
    monkeypatch: pytest.MonkeyPatch, now: list[float]
) -> None:
    left_the_deck: list[bool] = []

    def wanted() -> None:
        if left_the_deck:
            raise children.NotRequested("no longer requested")

    stream, left, progress = growing(monkeypatch, now, wanted)
    stopped = Event()
    blocks = stream.blocks(stopped)
    assert next(blocks) == b"part"
    now[0] += standby.WAIT
    progress(0.2)
    assert left() == standby.RECHECK
    left_the_deck.append(True)
    now[0] += standby.WAIT
    assert left() == standby.RECHECK
    stopped.set()
    assert not list(blocks)
    assert left() <= 0
    left_the_deck.clear()
    again = Event()
    blocks = stream.blocks(again)
    assert next(blocks) == b"part"
    progress(0.3)
    heard = now[0]
    now[0] += standby.HUNG - 1.0
    assert left() == standby.RECHECK
    again.set()
    assert not list(blocks)
    assert end_of(now, left) == heard + standby.HUNG


@pytest.mark.parametrize(
    ("asking", "age", "ends"),
    (
        (NEXT, standby.PREPARE - 1.0, 2 * standby.PREPARE - 1.0),
        (DECK, standby.PREPARE - 1.0, standby.PREPARE - 1.0 + standby.WAIT),
        (DECK, 1.0, standby.PREPARE),
    ),
)
def test_a_download_lasts_as_long_as_the_last_request_waits_and_no_longer(
    monkeypatch: pytest.MonkeyPatch,
    now: list[float],
    asking: Resolve,
    age: float,
    ends: float,
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(EARLY, lambda: True)
    [call] = calls
    now[0] = age
    ended: list[float] = []

    def look() -> None:
        ended.append(end_of(now, call[2]))
        now[0] = age

    def leaves() -> None:
        look()
        if len(ended) > 1:
            raise children.NotRequested("no longer requested")

    pending = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(standby, "wait", pending)
    assert standby.audio(asking, REF[8:], leaves) is None
    look()
    assert ended == [standby.PREPARE, ends, standby.PREPARE]
    ended.clear()

    def refuse() -> Resolved:
        look()
        raise children.SourceFailed("403")

    def complete(futures: list[Future[Any]], timeout: float) -> Any:
        look()
        finish(call)
        return wait(futures, timeout=timeout)

    monkeypatch.setattr(standby, "wait", complete)
    stream = refuse if asking == DECK else None
    assert standby.audio(asking, REF[8:], lambda: None, stream) is not None
    assert set(ended) == {ends}
