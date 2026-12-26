from dataclasses import replace
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

import ritmelli.features
from ritmelli.features.queue.on_deck_stream_test import DENIED
from ritmelli.kernel import Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, run, standby
from ritmelli.sources.children import SourceFailed, SourceGone, SourceLate, SourceQuit
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_similar_test import FINDING, LOADING, QUEUE
from ritmelli.sources.run_test import plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache

type Told = list[dict[str, Any]]

SECRETS = ("Nome Secreto", "busca secreta", "dQw4w9WgXcQ", "fulano")
TEXT = f"[youtube] {' '.join(SECRETS)} is not available"
BOT = "Sign in to confirm you're not a bot"
PLANTED = replace(DECK, ref="youtube:dQw4w9WgXcQ")
HOW = {
    SourceLate(TEXT): "late",
    SourceGone(TEXT): "quit",
    SourceFailed(TEXT): "refused",
    SourceFailed(f"{TEXT} <urlopen error [Errno 11001] getaddrinfo failed>"): "offline",
}
OFFLINE = (
    "[Errno 11001] getaddrinfo failed",
    "HTTPSConnection(host='www.youtube.com', port=443): Failed to establish a new",
    "Unable to download webpage: <urlopen error [WinError 10051]>",
    "The read operation timed out",
    "the youtube source didn't answer in 15 s",
    "Unable to download API page: ('Connection aborted.', ConnectionResetError(10054,",
    'Got error: ("Connection broken: ConnectionResetError(10054,',
    "Unable to download API page: [SSL: UNEXPECTED_EOF_WHILE_READING]",
    "Got error: 60000 bytes read, 940000 more expected. Giving up after 10 retries",
)
REFUSED = (
    BOT,
    "HTTP Error 503: Service Unavailable",
    "YouTube didn't give an audio address",
    "Unable to extract initial player response",
    "Failed to resolve url (does the playlist exist?)",
    "Private video. Sign in if you've been granted access to this video",
    DENIED.reason,
)


def codes(recorded: Told) -> list[str]:
    return [told["code"] for told in recorded]


def plant(monkeypatch: pytest.MonkeyPatch, error: SourceFailed) -> None:
    def once(*call: Any) -> None:
        call[-1](error)

    empty_cache(monkeypatch)
    monkeypatch.setattr(children, "once", once)


def test_a_standby_that_fails_tells_how_and_the_reply_is_still_of_the_address(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    events: list[Event] = []
    for error in HOW:
        plant(monkeypatch, error)
        plant_ask(monkeypatch, SourceFailed(BOT))
        run.resolve(PLANTED, events.append)
    delayed(monkeypatch)
    pause = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(children, "clock", count(0.0, standby.WAIT).__next__)
    monkeypatch.setattr(standby, "wait", pause)
    run.resolve(PLANTED, events.append)
    assert codes(recorded) == [f"standby.{how}" for how in (*HOW.values(), "late")]
    assert events == [ResolveFailed(PLANTED, BOT)] * len(recorded)
    assert not [secret for secret in SECRETS if secret in repr(recorded)]


def test_the_text_tells_a_pc_with_no_connection_from_a_source_that_refused(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    for text in (*OFFLINE, *REFUSED):
        plant(monkeypatch, SourceFailed(text))
        assert standby.audio(DECK, DECK.ref[8:], lambda: None) is None
    offline = ["standby.offline"] * len(OFFLINE)
    assert codes(recorded) == offline + ["standby.refused"] * len(REFUSED)


def test_what_nobody_asks_for_any_more_tells_nothing(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    pause = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(standby, "wait", pause)
    posted: list[Event] = []
    for request, state, left in ((NEXT, FINDING, QUEUE), (DECK, LOADING, State())):
        delayed(monkeypatch)
        keeper = Recording(discover(ritmelli.features), {}, state)
        now = keeper.snapshot()
        later = now._replace(state=left)
        snapshots = Mock(side_effect=[now, now, later, later])
        monkeypatch.setattr(keeper, "snapshot", snapshots)
        run.resolve(request, keeper.post)
        posted += keeper.posted
    dropped = "no longer requested"
    assert posted == [ResolveFailed(NEXT, dropped), ResolveFailed(DECK, dropped)]
    pause.assert_called_once()
    assert recorded == []


def test_an_address_that_fails_after_its_file_played_is_no_failure_of_the_standby(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = delayed(monkeypatch)
    standby.prepare(EARLY, lambda: True)
    (Path(calls[-1][1]["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    calls[-1][-2](0.3)
    events: list[Event] = []
    run.resolve(DECK, events.append)
    for error in (SourceFailed(BOT), SourceQuit(BOT), KeyError(BOT), TypeError(BOT)):
        plant_ask(monkeypatch, error)
        standby.kept[DECK.ref].can_stream = True
        capsys.readouterr()
        run.resolve(BACKUP, events.append)
        said = f"autoplay: {type(error).__name__} preparing abcdefghijk\n"
        assert capsys.readouterr().err.startswith(said)
    growing, *again = events
    assert isinstance(growing, Resolved)
    assert again == [ResolveFailed(BACKUP, "403")] * 4
    assert recorded == []


def test_a_child_that_ends_without_an_answer_is_late_from_just_before_its_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])
    child = Mock()
    opened = Mock(return_value=child)
    monkeypatch.setattr(children, "open_child", opened)
    told: list[SourceFailed] = []
    find = run.FIND_TIMEOUT
    limit, margin = 5.0 + find, max(children.LATE_MARGIN, 1 / 32)
    early, late = limit - 1.0, limit - margin
    for timeout, at in ((find, early), (find, late), (None, 9e9)):
        now[0] = 5.0
        children.once("planted", {}, timeout, lambda _: None, told.append)
        now[0] = at
        opened.call_args.args[1](None)
    child.send.side_effect = OSError(22, "Invalid argument")
    children.once("planted", {}, None, lambda _: None, told.append)
    assert list(map(children.how, told)) == ["quit", "late", "quit", "quit"]
