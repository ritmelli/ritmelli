from collections.abc import Callable
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

import ritmelli.features
from ritmelli.features.queue.on_deck_stream_test import DENIED
from ritmelli.kernel import Emit, Event, State
from ritmelli.kernel.command import discover
from ritmelli.sources import children, effects, run, standby
from ritmelli.sources.children import SourceFailed, SourceLate, SourceQuit
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_download_test import Recording
from ritmelli.sources.run_similar_test import FINDING, LOADING, QUEUE
from ritmelli.sources.run_test import plant_ask, plant_source
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, NEXT, empty_cache

type Told = list[dict[str, Any]]

LINK = "youtube:https://youtu.be/dQw4w9WgXcQ"
SECRETS = ("Nome Secreto", "busca secreta", "dQw4w9WgXcQ", "fulano")
TEXT = f"[youtube] {' '.join(SECRETS)} is not available"
BOT = "Sign in to confirm you're not a bot"
HIT = effects.Hit(LINK, "Nome Secreto", 158.0, "fulano", None)
SECOND = Resolve(LINK, attempt=2, lane="transition.next")
TEMPO = Resolve(LINK, lane="autoplay.tempo")
SIMILAR = effects.FindSimilar(LINK, 5, 60.0, 600.0)
SEARCH = effects.SearchTracks("busca secreta", 2, 0)
SONGS = effects.FindSongs("busca secreta", 3)
ASKED: dict[str, Callable[[Emit], None]] = {
    "stream": lambda emit: run.resolve(Resolve(LINK, lane="deck.load"), emit),
    "next": lambda emit: run.resolve(SECOND, emit),
    "analysis": lambda emit: run.resolve(Resolve(LINK, lane="library.analyze"), emit),
    "analysis of a tempo": lambda emit: run.resolve(TEMPO, emit),
    "similar": lambda emit: run.find_similar(SIMILAR, emit),
    "album": lambda emit: run.find_album_track(effects.FindAlbumTrack(HIT, ""), emit),
    "channel": lambda emit: run.find_channel(effects.FindChannel(LINK), emit),
    "search": lambda emit: run.search_tracks(SEARCH, emit),
    "songs": lambda emit: run.find_songs(SONGS, emit),
    "download": lambda emit: run.download_audio(effects.DownloadAudio("j", LINK), emit),
}
HOW = {
    SourceLate(TEXT): "late",
    SourceQuit(TEXT): "quit",
    SourceFailed(TEXT): "refused",
    SourceFailed(f"{TEXT} <urlopen error [Errno 11001] getaddrinfo failed>"): "offline",
    OSError(TEXT): "not_started",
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


def plant(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def once(*call: Any) -> None:
        if not isinstance(error, SourceFailed):
            raise error
        call[-1](error)

    plant_ask(monkeypatch, error)
    monkeypatch.setattr(children, "ask_reserve", Mock(side_effect=error))
    monkeypatch.setattr(children, "once", once)


def test_each_request_tells_its_name_and_how_it_failed_and_a_defect_of_ours_is_a_fault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    def started(target: Callable[..., None], args: Any, **_: Any) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: target(*args))

    monkeypatch.setattr(run, "threading", SimpleNamespace(Thread=started))
    monkeypatch.setattr(run, "downloads", tmp_path)
    for error in (*HOW, KeyError(TEXT)):
        plant(monkeypatch, error)
        for ask in ASKED.values():
            ask(lambda _: None)
    told, faults = recorded[: len(HOW) * len(ASKED)], recorded[len(HOW) * len(ASKED) :]
    names = [name.split()[0] for name in ASKED]
    assert codes(told) == [f"source.{n}_{how}" for how in HOW.values() for n in names]
    first, analysis = {"attempt": 1, "recommended": 0}, {"attempt": 1}
    numbers = [first, first | {"attempt": 2}, *[analysis] * 2, *[{}] * (len(ASKED) - 4)]
    assert [each["numbers"] for each in told] == numbers * len(HOW)
    places = "resolve similar album_track channel search songs download".split()
    assert [(each["where"], each["opens"]) for each in faults] == [
        (place, True) for place in places
    ]
    assert not [secret for secret in SECRETS if secret in repr(recorded)]


def test_the_text_tells_a_pc_with_no_connection_from_a_source_that_refused(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    for text in (*OFFLINE, *REFUSED):
        plant(monkeypatch, SourceFailed(text))
        ASKED["stream"](lambda _: None)
    offline = ["source.stream_offline"] * len(OFFLINE)
    assert codes(recorded) == offline + ["source.stream_refused"] * len(REFUSED)


def test_what_nobody_asks_for_any_more_tells_nothing(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    pause = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(standby, "wait", pause)
    posted: list[Event] = []
    for request, state, left in ((NEXT, FINDING, QUEUE), (BACKUP, LOADING, State())):
        delayed(monkeypatch)
        keeper = Recording(discover(ritmelli.features), {}, state)
        now = keeper.snapshot()
        later = now._replace(state=left)
        snapshots = Mock(side_effect=[now, now, later, later])
        monkeypatch.setattr(keeper, "snapshot", snapshots)
        run.resolve(request, keeper.post)
        posted += keeper.posted
    skipped = ResolveFailed(NEXT, "no longer requested")
    assert posted == [skipped, ResolveFailed(BACKUP, "403")]
    pause.assert_called_once()
    assert recorded == []


def test_an_address_the_standby_makes_up_for_is_told_apart_from_a_stream_with_none(
    monkeypatch: pytest.MonkeyPatch, recorded: Told, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = delayed(monkeypatch)
    plant_ask(monkeypatch, SourceFailed(BOT))
    events: list[Event] = []
    with monkeypatch.context() as local:
        save_on_wait(local, calls)
        run.resolve(DECK, events.append)
    empty_cache(monkeypatch)
    run.resolve(BACKUP, events.append)
    standby.prepare(EARLY, lambda: True)
    (Path(calls[-1][1]["folder"]) / "abcdefghijk.webm").write_bytes(b"part")
    calls[-1][-2](0.3)
    run.resolve(DECK, events.append)
    capsys.readouterr()
    for error in (SourceFailed(BOT), SourceQuit(BOT), KeyError(BOT), TypeError(BOT)):
        plant_ask(monkeypatch, error)
        standby.kept[DECK.ref].can_stream = True
        run.resolve(BACKUP, events.append)
        said = f"autoplay: {type(error).__name__} preparing abcdefghijk\n"
        assert capsys.readouterr().err.startswith(said)
    saved, down, growing, *again = events
    assert isinstance(saved, Resolved) and isinstance(growing, Resolved)
    assert [down, *again] == [ResolveFailed(BACKUP, "403")] * 5
    assert not [told for told in recorded if told.get("code", "").startswith("standby")]
    asked = {"attempt": 1, "recommended": 1}
    assert [(told["code"], told["numbers"]) for told in recorded[:4]] == [
        ("source.stream_refused", asked | {"recovered": 1}),
        ("source.stream_no_standby", asked),
        ("source.stream_refused", asked),
        ("source.stream_no_standby", asked),
    ]


def test_a_standby_that_fails_too_tells_how_before_the_address(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    hows = {how: error for error, how in HOW.items() if isinstance(error, SourceFailed)}
    for error in hows.values():
        empty_cache(monkeypatch)
        plant(monkeypatch, error)
        plant_ask(monkeypatch, SourceFailed(BOT))
        run.resolve(DECK, lambda _: None)
    delayed(monkeypatch)
    pause = Mock(return_value=SimpleNamespace(done=False))
    monkeypatch.setattr(children, "clock", count(0.0, standby.WAIT).__next__)
    monkeypatch.setattr(standby, "wait", pause)
    run.resolve(DECK, lambda _: None)
    standbys = [f"standby.{how}" for how in (*hows, "late")]
    assert codes(recorded)[::2] == standbys
    assert codes(recorded)[1::2] == ["source.stream_refused"] * len(standbys)


def test_a_child_that_ends_without_an_answer_is_late_from_just_before_its_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    plant_source(monkeypatch)
    monkeypatch.setattr(run, "downloads", tmp_path)
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])
    child = Mock()
    opened = Mock(return_value=child)
    monkeypatch.setattr(children, "open_child", opened)
    early, late = 4.0 + run.FIND_TIMEOUT, 5.0 + run.FIND_TIMEOUT - children.LATE_MARGIN
    for name, at in (("similar", early), ("similar", late), ("download", 9e9)):
        now[0] = 5.0
        ASKED[name](lambda _: None)
        now[0] = at
        opened.call_args.args[1](None)
    child.send.side_effect = OSError(22, "Invalid argument")
    ASKED["download"](lambda _: None)
    hows = ("similar_quit", "similar_late", "download_quit", "download_quit")
    assert codes(recorded) == [f"source.{how}" for how in hows]
