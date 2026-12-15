from collections import OrderedDict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_test import STREAM, plant_ask

REF = "youtube:abcdefghijk"
NEXT = Resolve(REF, similar=True, lane="transition.next")
DECK = Resolve(REF, similar=True, lane="deck.load")


def plant_download(monkeypatch: pytest.MonkeyPatch, data: bytes | None) -> list[Path]:
    files: list[Path] = []

    def once(
        name: str,
        request: Mapping[str, Any],
        _timeout: float,
        _progress: Callable[[float], None],
        done: Callable[[Any], None],
    ) -> None:
        assert name == "youtube" and request["op"] == "download"
        target = request["target"]
        file = Path(request["folder"]) / f"{target}.webm"
        files.append(file)
        if data is None:
            done(children.SourceFailed("download failed"))
            return
        file.write_bytes(data)
        done({"file": file.name, "hit": SENT | {"ref": f"youtube:{target}"}})

    monkeypatch.setattr(standby, "kept", OrderedDict[str, standby.Pending]())
    monkeypatch.setattr(children, "once", once)
    return files


def test_the_deck_reuses_the_audio_prepared_for_a_transition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch)
    events: list[Event] = []
    run.resolve(NEXT, events.append)
    run.resolve(DECK, events.append)
    [file] = files
    assert file.read_bytes() == b"audio"
    assert asked == []
    assert events == [
        Resolved(effect, str(file), "abcdefghijk", 186.0, "Paper Moons", "Lumen Vale")
        for effect in (NEXT, DECK)
    ]


@pytest.mark.parametrize("data", [None, b""])
def test_a_failed_or_empty_download_falls_back_to_the_stream_and_can_be_retried(
    monkeypatch: pytest.MonkeyPatch, data: bytes | None
) -> None:
    files = plant_download(monkeypatch, data)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    run.resolve(NEXT, events.append)
    run.resolve(DECK, events.append)
    assert events == [Resolved(NEXT, STREAM), Resolved(DECK, STREAM)]
    assert len(asked) == len(files) == 2
    assert not any(file.parent.exists() for file in files)


def test_a_manual_play_uses_the_stream_without_preparing_a_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    effect = Resolve(REF, lane="deck.load")
    run.resolve(effect, events.append)
    assert events == [Resolved(effect, STREAM)]
    assert files == []


def test_a_refused_stream_after_a_failed_download_reports_one_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, None)
    asked = plant_ask(monkeypatch, children.SourceFailed("403"))
    events: list[Event] = []
    run.resolve(DECK, events.append)
    assert events == [ResolveFailed(DECK, "403")]
    assert len(files) == len(asked) == 1


def test_replacing_the_next_track_keeps_the_one_on_air_available_for_seek(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = plant_download(monkeypatch, b"audio")
    events: list[Event] = []
    run.resolve(NEXT, events.append)
    for letter in "bcd":
        effect = Resolve(
            f"youtube:{letter * 11}", similar=True, on_air=REF, lane="transition.next"
        )
        run.resolve(effect, events.append)
    playing, removed, *recent = files
    assert playing.is_file() and all(file.is_file() for file in recent)
    assert not removed.parent.exists()
    run.resolve(Resolve("youtube:eeeeeeeeeee", similar=True), events.append)
    assert not recent[0].parent.exists()
