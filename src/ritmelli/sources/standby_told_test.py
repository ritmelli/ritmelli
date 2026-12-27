from collections.abc import Callable
from dataclasses import replace
from itertools import count
from pathlib import Path
from threading import Event as Stop
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

import ritmelli.features
from ritmelli.features.queue.on_deck_stream_test import DENIED
from ritmelli.kernel import Emit, Event, State
from ritmelli.kernel.command import discover
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.sources import children, run, standby
from ritmelli.sources.children import SourceFailed, SourceGone, SourceLate, SourceQuit
from ritmelli.sources.effects import Resolved, ResolveFailed
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_similar_test import FINDING, LOADING, QUEUE
from ritmelli.sources.run_test import plant_ask
from ritmelli.sources.skip_test import BACKUP, CHOSEN, delayed
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache, prepared

type Told = list[dict[str, Any]]

TEXT = f"[youtube] {' '.join(SECRETS)} is not available"
BOT = "Sign in to confirm you're not a bot"
BROKEN = "Unable to extract initial player response"
NO_ADDRESS = "YouTube didn't give an audio address"
PRIVATE = "Private video. Sign in if you've been granted access to this video"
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
    "Unable to download API page: [SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1000)",
    "Got error: 60000 bytes read, 940000 more expected. Giving up after 10 retries",
)
REFUSED = (
    BOT,
    "HTTP Error 503: Service Unavailable",
    NO_ADDRESS,
    BROKEN,
    "Failed to resolve url (does the playlist exist?)",
    PRIVATE,
    DENIED.reason,
)


def codes(recorded: Told) -> list[str]:
    return [told["code"] for told in recorded]


def plant(monkeypatch: pytest.MonkeyPatch, error: SourceFailed) -> None:
    def once(*call: Any) -> None:
        call[-1](error)

    empty_cache(monkeypatch)
    monkeypatch.setattr(children, "once", once)


def play_what_came(monkeypatch: pytest.MonkeyPatch, emit: Emit) -> Callable[..., None]:
    calls = delayed(monkeypatch)
    standby.prepare(EARLY, lambda: True)
    [(_, request, _, progress, done)] = calls
    (Path(request["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    progress(0.3)
    run.resolve(DECK, emit)
    return done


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
    files = [f"standby.{how}" for how in (*HOW.values(), "late")]
    assert codes(recorded)[::2] == files
    assert codes(recorded)[1::2] == ["source.stream_refused"] * len(files)
    assert events == [ResolveFailed(PLANTED, BOT)] * len(files)
    assert not [secret for secret in SECRETS if secret in repr(recorded)]


def test_the_text_tells_a_pc_with_no_connection_from_a_source_that_refused(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    for text in (*OFFLINE, *REFUSED):
        plant(monkeypatch, SourceFailed(text))
        assert prepared(DECK) is None
    offline = ["standby.offline"] * len(OFFLINE)
    assert codes(recorded) == offline + ["standby.refused"] * len(REFUSED)


def test_what_nobody_asks_for_any_more_tells_nothing(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    pause = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(standby, "wait", pause)
    posted: list[Event] = []
    on_deck = [(asked, LOADING, State()) for asked in (DECK, BACKUP)]
    for request, state, left in ((NEXT, FINDING, QUEUE), *on_deck):
        delayed(monkeypatch)
        keeper = Recording(discover(ritmelli.features), {}, state)
        now = keeper.snapshot()
        later = now._replace(state=left)
        snapshots = Mock(side_effect=[now, now, later, later])
        monkeypatch.setattr(keeper, "snapshot", snapshots)
        run.resolve(request, keeper.post)
        posted += keeper.posted
    dropped = "no longer requested"
    replies = ((NEXT, dropped), (DECK, dropped), (BACKUP, "403"))
    assert posted == [ResolveFailed(*reply) for reply in replies]
    pause.assert_called_once()
    assert recorded == []


def test_a_file_that_fails_while_the_deck_plays_it_tells_how(
    monkeypatch: pytest.MonkeyPatch,
    recorded: Told,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    whole = {"file": "abcdefghijk.webm", "hit": SENT | {"ref": DECK.ref}}
    for answer, state in (
        (SourceLate(TEXT), LOADING),
        (whole | {"file": "other.webm"}, LOADING),
        (whole, LOADING),
        (SourceLate(TEXT), State()),
    ):
        keeper = Recording(discover(ritmelli.features), {}, LOADING)
        ends = play_what_came(monkeypatch, keeper.post)
        now = keeper.snapshot()._replace(state=state)
        monkeypatch.setattr(keeper, "snapshot", Mock(return_value=now))
        ends(answer)
    assert codes(recorded) == ["standby.late", "standby.malformed"]
    assert capsys.readouterr().err.split()[1::4] == ["SourceLate", "KeyError"]
    assert not [secret for secret in SECRETS if secret in repr(recorded)]
    ends = play_what_came(monkeypatch, lambda _: None)
    run.resolve(CHOSEN, lambda _: None)
    stream = standby.kept[DECK.ref].ready.result()
    assert stream
    reader = stream.blocks(Stop())
    assert next(reader) == b"part"
    ends(SourceLate(TEXT))
    assert Path(stream).exists()
    reader.close()
    assert capsys.readouterr().err == "backup: SourceLate preparing abcdefghijk\n"
    assert not Path(stream).parent.exists() and not standby.kept
    assert not caplog.records


def test_an_address_that_fails_after_its_file_tells_nothing_more_of_the_file(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capsys: pytest.CaptureFixture[str]
) -> None:
    events: list[Event] = []
    play_what_came(monkeypatch, events.append)(SourceGone(BOT))
    assert capsys.readouterr().err == "autoplay: SourceGone preparing abcdefghijk\n"
    keeper = Recording(discover(ritmelli.features), {}, LOADING)
    now = keeper.snapshot()
    later = now._replace(state=State())
    monkeypatch.setattr(keeper, "snapshot", Mock(side_effect=[now, now, now, later]))
    errors = (SourceFailed(BOT), SourceQuit(BOT), KeyError(BOT), TypeError(BOT))
    turns = [(error, events.append) for error in errors]
    for error, emit in (*turns, (SourceFailed(BOT), keeper.post)):
        plant_ask(monkeypatch, error)
        standby.kept[DECK.ref].can_stream = True
        run.resolve(BACKUP, emit)
        said = f"autoplay: {type(error).__name__} preparing abcdefghijk\n"
        assert capsys.readouterr().err.startswith(said)
    growing, *again = events
    assert isinstance(growing, Resolved)
    assert again + keeper.posted == [ResolveFailed(BACKUP, "403")] * 5
    told = [each.get("code") or each["where"] for each in recorded]
    asked = ("source.stream_refused", "source.stream_quit", "resolve", "resolve")
    then = [each for how in asked for each in (how, "source.stream_no_standby")]
    assert told == ["standby.quit", *then, "source.stream_refused"]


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
