from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any, Literal

import pytest

import ritmelli.features
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.tuning import STREAM_AHEAD
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import State
from ritmelli.kernel.command import discover
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.sources.prepare_test import EARLY, FIRST, NOW
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_similar_test import FINDING, LOADING
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed
from ritmelli.sources.standby_test import DECK, NEXT, REF

BUFFER = STREAM_AHEAD * BLOCK / RATE


class Night:
    """The app at a moment that the scenario moves, with the download of one song."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 0.0
        self.state = FIRST
        self.calls = delayed(monkeypatch)
        self.keeper = Recording(discover(ritmelli.features), {}, FIRST)
        monkeypatch.setattr(children, "clock", lambda: self.now)
        first = self.keeper.snapshot()
        monkeypatch.setattr(
            self.keeper, "snapshot", lambda: first._replace(state=self.state)
        )

    def deck(
        self,
        status: Literal["loading", "playing", "paused"],
        starting: bool = False,
        ref: str = REF,
    ) -> None:
        track = Track(ref, "First", similar=True)
        self.state = State().put(PlaybackState(track, status, starting=starting))

    def asks(self, effect: Resolve) -> object:
        run.resolve(effect, self.keeper.post)
        return self.keeper.posted[-1]

    def plays(self, effect: Resolve) -> Growing:
        hit = self.asks(effect)
        assert isinstance(hit, Resolved) and isinstance(hit.stream, Growing)
        return hit.stream

    def piece(self) -> float:
        [(_, request, _, progress, _)] = self.calls
        (Path(request["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
        progress(0.1)
        return self.now

    def left(self) -> float:
        return self.calls[0][2]()

    def ends(self) -> float:
        now = self.now
        while (seconds := self.left()) > 0:
            self.now += seconds
        end, self.now = self.now, now
        self.left()
        return end


@pytest.mark.parametrize(
    ("refused", "limit", "asked"),
    ((False, standby.PREPARE, 3.0), (True, standby.WAIT, 7.0)),
)
def test_the_deck_has_time_to_open_the_file_it_got_while_its_song_stays(
    monkeypatch: pytest.MonkeyPatch, refused: bool, limit: float, asked: float
) -> None:
    plant_ask(monkeypatch, {"stream": STREAM})
    night = Night(monkeypatch)
    if refused:
        night.deck("loading", starting=True)
        assert night.asks(DECK) == Resolved(DECK, STREAM)
    else:
        run.prepare_audio(EARLY, night.keeper.post)
    assert night.ends() == limit
    night.now = asked - 2.0
    piece = night.piece()
    night.now = asked
    night.deck("loading", starting=True)
    night.plays(BACKUP if refused else DECK)
    assert night.ends() == max(limit, asked + standby.WAIT)
    night.deck("playing", ref=NOW.ref)
    assert night.ends() == limit
    night.deck("playing")
    assert night.ends() == max(limit, asked + standby.WAIT)
    night.deck("loading")
    assert night.ends() == piece + FREEZE_S


def test_a_download_lasts_while_the_deck_reads_it_until_it_hangs_or_the_deck_is_dry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    night = Night(monkeypatch)
    run.prepare_audio(EARLY, night.keeper.post)
    night.now = standby.PREPARE - 1.0
    piece = night.piece()
    night.deck("loading", starting=True)
    stream = night.plays(DECK)
    closed = 0.0
    for gap in (3.0, 25.0, BUFFER - 1.0):
        stopped = Event()
        blocks = stream.blocks(stopped)
        assert next(blocks) == b"part"
        assert night.ends() == piece + BUFFER
        piece = night.piece()
        night.now += 1.0
        for status in ("playing", "paused"):
            night.deck(status)
            assert night.ends() == piece + BUFFER
        night.deck("loading")
        assert night.ends() == piece + FREEZE_S
        night.deck("playing", ref=NOW.ref)
        assert night.ends() == piece + BUFFER
        night.deck("playing")
        closed = night.now = piece + gap
        assert night.left() == standby.RECHECK
        stopped.set()
        assert not list(blocks)
        assert night.ends() == min(closed + standby.WAIT, piece + BUFFER)
    night.now = closed + standby.WAIT - 1.0
    night.piece()
    night.deck("loading")
    assert night.ends() == closed + standby.WAIT
    night.deck("playing", ref=NOW.ref)
    assert night.left() <= 0


@pytest.mark.parametrize(
    ("asking", "asked"),
    ((NEXT, standby.PREPARE - 1.0), (DECK, standby.PREPARE - 1.0), (DECK, 1.0)),
)
def test_a_request_holds_the_download_past_its_limit_only_while_it_waits(
    monkeypatch: pytest.MonkeyPatch, asking: Resolve, asked: float
) -> None:
    night = Night(monkeypatch)
    run.prepare_audio(EARLY, night.keeper.post)
    late = asked + (standby.PREPARE if asking == NEXT else standby.WAIT) - 1.0
    others: list[Resolve] = []
    held: list[float] = []
    given = False

    def look() -> None:
        night.now = late
        held.append(night.left())

    def answer(*_asked: Any) -> dict[str, str]:
        look()
        if given:
            return {"stream": STREAM}
        raise children.SourceFailed("403")

    def leave(_futures: object, timeout: float) -> Any:
        look()
        if others:
            night.asks(others.pop())
            look()
        night.state = State()
        return SimpleNamespace(done=False)

    monkeypatch.setattr(children, "ask", answer)
    monkeypatch.setattr(standby, "wait", leave)
    for given, other in ((False, None), (False, NEXT), (True, None)):
        others.extend([other] if other else [])
        night.now, night.state = asked, FINDING.put(LOADING[PlaybackState])
        assert isinstance(night.asks(asking), Resolved) == (given and asking == DECK)
        assert night.ends() == max(standby.PREPARE, late)
    assert held and set(held) == {standby.RECHECK}
