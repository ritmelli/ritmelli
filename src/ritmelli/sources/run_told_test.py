from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.kernel import Emit, Event
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.sources import children, effects, run
from ritmelli.sources.children import SourceFailed, SourceQuit
from ritmelli.sources.children_test import plant_child
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_test import plant_ask
from ritmelli.sources.skip_test import BACKUP, delayed, save_on_wait
from ritmelli.sources.standby_test import DECK, empty_cache
from ritmelli.sources.standby_told_test import BOT, HOW, TEXT, Told, codes

LINK = "youtube:https://youtu.be/dQw4w9WgXcQ"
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
NAMES = [name.split()[0] for name in ASKED]
FAILURES = HOW | {SourceQuit(TEXT): "quit", OSError(TEXT): "not_started"}


def plant(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def once(*call: Any) -> None:
        if not isinstance(error, SourceFailed):
            raise error
        call[-1](error)

    plant_ask(monkeypatch, error)
    monkeypatch.setattr(children, "ask_reserve", Mock(side_effect=error))
    monkeypatch.setattr(children, "once", once)


def run_at_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def started(target: Callable[..., None], args: Any, **_: Any) -> SimpleNamespace:
        return SimpleNamespace(start=lambda: target(*args))

    monkeypatch.setattr(run, "threading", SimpleNamespace(Thread=started))
    monkeypatch.setattr(run, "downloads", tmp_path)


def test_each_request_tells_its_name_and_how_it_failed_and_a_defect_of_ours_is_a_fault(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    run_at_once(monkeypatch, tmp_path)
    for error in (*FAILURES, KeyError(TEXT)):
        plant(monkeypatch, error)
        for ask in ASKED.values():
            ask(lambda _: None)
    failed = len(FAILURES) * len(ASKED)
    told, faults = recorded[:failed], recorded[failed:]
    hows = FAILURES.values()
    assert codes(told) == [f"source.{name}_{how}" for how in hows for name in NAMES]
    first, analysis = {"attempt": 1, "recommended": 0}, {"attempt": 1}
    numbers = [first, first | {"attempt": 2}, *[analysis] * 2, *[{}] * (len(ASKED) - 4)]
    assert [each["numbers"] for each in told] == numbers * len(FAILURES)
    places = "resolve similar album_track channel search songs download".split()
    assert [(each["where"], each["opens"]) for each in faults] == [
        (place, True) for place in places
    ]
    assert not [secret for secret in SECRETS if secret in repr(recorded)]


def test_a_child_that_quits_before_its_request_is_told_apart_from_one_that_cannot_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recorded: Told
) -> None:
    run_at_once(monkeypatch, tmp_path)
    plant_child(monkeypatch)
    monkeypatch.setattr(children, "Thread", Mock())
    monkeypatch.setattr(run, "Timer", Mock())
    child = Mock()
    child.send.side_effect = OSError(22, "Invalid argument")
    events: list[Event] = []
    for opened in (Mock(return_value=child), Mock(side_effect=OSError(TEXT))):
        monkeypatch.setattr(children, "open_child", opened)
        for ask in ASKED.values():
            ask(events.append)
    hows = ("quit", "not_started")
    assert codes(recorded) == [f"source.{name}_{how}" for how in hows for name in NAMES]
    assert effects.SearchFailed(SEARCH, "[Errno 22] Invalid argument") in events


def test_an_address_its_file_makes_up_for_is_told_apart_from_a_song_that_fell_with_none(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    calls = delayed(monkeypatch)
    plant_ask(monkeypatch, SourceFailed(BOT))
    events: list[Event] = []
    with monkeypatch.context() as local:
        save_on_wait(local, calls)
        run.resolve(DECK, events.append)
    empty_cache(monkeypatch)
    run.resolve(BACKUP, events.append)
    saved, down = events
    assert isinstance(saved, Resolved) and down == ResolveFailed(BACKUP, "403")
    asked = {"attempt": 1, "recommended": 1}
    assert [(told["code"], told["numbers"]) for told in recorded] == [
        ("source.stream_refused", asked | {"recovered": 1}),
        ("source.stream_no_standby", asked),
    ]
