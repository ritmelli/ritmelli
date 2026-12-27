import threading
from collections.abc import Generator
from dataclasses import replace
from math import inf
from pathlib import Path
from threading import Event
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.audio import growing
from ritmelli.audio.growing import Growing
from ritmelli.ports.ffmpeg.tuning import EXIT_S, FREEZE_S
from ritmelli.ports.process.child import Child
from ritmelli.sources import children, standby
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_test import STREAM
from ritmelli.sources.skip_pending_test import stopped
from ritmelli.sources.skip_test import BACKUP, delayed
from ritmelli.sources.standby_test import DECK, prepared

PLAYED = Resolved(DECK, STREAM)
OTHER = replace(DECK, ref="youtube:bbbbbbbbbbb")


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    moment = [0.0]
    monkeypatch.setattr(children, "clock", lambda: moment[0])
    monkeypatch.setattr(growing, "monotonic", children.clock)
    return moment


def reading(stream: Growing) -> Generator[bytes]:
    blocks = stream.blocks(Event())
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

    def opened(self, effect: Resolve) -> Generator[bytes]:
        hit = prepared(effect)
        assert hit and isinstance(hit.stream, Growing)
        return reading(hit.stream)

    def ends(self) -> float:
        [kept] = self._now
        while (seconds := self.left()) > 0:
            self._now[0] += seconds
        end, self._now[0] = self._now[0], kept
        return end


def test_only_a_read_extends_the_download_even_between_polls(
    monkeypatch: pytest.MonkeyPatch, now: list[float]
) -> None:
    calls, limit = delayed(monkeypatch), standby.PREPARE
    standby.prepare(EARLY, lambda: True)
    [download] = [Download(call, now) for call in calls]
    assert download.left() == standby.RECHECK and download.ends() == limit
    now[0] = limit - 0.375
    download.piece()
    hit = prepared(DECK)
    assert hit and isinstance(hit.stream, Growing)
    assert hit.stream.last_read == -inf
    assert download.ends() == limit
    now[0] = limit - standby.RECHECK
    assert download.left() == standby.RECHECK
    now[0] = limit - 0.2
    blocks = reading(hit.stream)
    now[0] = closed = limit - 0.005
    blocks.close()
    now[0] = limit
    assert download.ends() == closed + standby.SEEK


@pytest.mark.parametrize("refused", (False, True))
def test_past_its_limit_a_download_lasts_while_the_deck_reads_it_and_pieces_come(
    monkeypatch: pytest.MonkeyPatch, now: list[float], refused: bool
) -> None:
    calls = delayed(monkeypatch)
    if refused:
        assert standby.audio(DECK, "abcdefghijk", lambda: None, lambda: PLAYED)
    else:
        standby.prepare(EARLY, lambda: True)
    [download] = [Download(call, now) for call in calls]
    limit = standby.WAIT if refused else standby.PREPARE
    now[0] = 1.375
    download.piece()
    blocks = download.opened(BACKUP if refused else DECK)
    assert download.ends() == limit
    now[0] = limit - 0.375
    for _ in range(4):
        piece = download.piece()
        assert download.ends() == piece + FREEZE_S
        now[0] = piece + FREEZE_S - 0.125
    piece = download.piece()
    stream = standby.kept[DECK.ref].ready.result()
    assert stream is not None
    for closed in (0.625, FREEZE_S - 0.625):
        now[0] = piece + closed
        assert download.left() == standby.RECHECK
        blocks.close()
        assert download.ends() == piece + min(closed + standby.SEEK, FREEZE_S)
        now[0] = piece + min(closed + EXIT_S + 0.5, FREEZE_S - 0.125)
        blocks = reading(stream)
        assert download.ends() == piece + FREEZE_S
    blocks.close()
    now[0] += FREEZE_S / 2
    download.piece()
    assert download.left() <= 0


def test_two_downloads_at_once_have_each_its_own_reader_and_pieces(
    monkeypatch: pytest.MonkeyPatch, now: list[float]
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(EARLY, lambda: True)
    assert standby.audio(OTHER, "bbbbbbbbbbb", stopped) is None
    first, second = (Download(call, now) for call in calls)
    now[0] = standby.WAIT - 1.0
    second.piece()
    first.piece()
    reads, reads_too = first.opened(DECK), second.opened(OTHER)
    piece = later = now[0]
    while now[0] < 2 * standby.PREPARE:
        now[0] += 2.125
        piece = first.piece()
        now[0] += 1.25
        assert first.left() > 0 and second.left() > 0
        later = second.piece()
    assert (first.ends(), second.ends()) == (piece + FREEZE_S, later + FREEZE_S)
    reads_too.close()
    assert (first.ends(), second.ends()) == (piece + FREEZE_S, later + standby.SEEK)
    second.piece()
    reads.close()
    assert first.ends() == now[0] + standby.SEEK


def test_a_child_that_broke_as_its_limit_came_quit_and_is_not_late(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process, told = Mock(), list[children.SourceFailed]()
    process.poll.return_value = 70
    opened = Mock(return_value=Child(process))
    monkeypatch.setattr(children, "open_child", opened)
    before = set(threading.enumerate())
    children.once("planted", {}, lambda: 0.0, lambda _: None, told.append)
    for thread in set(threading.enumerate()) - before:
        thread.join(5.0)
    opened.call_args.args[1](None)
    assert list(map(children.how, told)) == ["quit"]
