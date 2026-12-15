from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.sources.run_find_test import SENT
from ritmelli.sources.run_test import STREAM, THUMB, plant_ask

REF = "youtube:abcdefghijk"
NEXT = Resolve(REF, similar=True, lane="transition.next")
DECK = Resolve(REF, similar=True, lane="deck.load")


def plant_download(monkeypatch: pytest.MonkeyPatch, data: bytes | None) -> list[Path]:
    files: list[Path] = []

    def once(name: str, request: dict[str, Any], *rest: Any) -> None:
        _, progress, done = rest
        assert standby.lock.locked() and callable(progress)
        assert name == "youtube" and request["op"] == "download"
        target = request["target"]
        file = Path(request["folder"]) / f"{target}.webm"
        files.append(file)
        if data is None:
            done(children.SourceFailed("download failed"))
            return
        file.write_bytes(data)
        hit = SENT | {"ref": f"youtube:{target}", "thumb": THUMB}
        done({"file": file.name, "hit": hit})

    monkeypatch.setattr(standby, "kept", OrderedDict[str, standby.Pending]())
    monkeypatch.setattr(children, "once", once)
    return files


def test_the_deck_reuses_prepared_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    asked = plant_ask(monkeypatch)
    events: list[Event] = []
    make = standby.TemporaryDirectory
    with patch.object(standby, "TemporaryDirectory", wraps=make) as folder:
        run.resolve(NEXT, events.append)
        run.resolve(DECK, events.append)
    folder.assert_called_once_with(prefix="ritmelli-next-", ignore_cleanup_errors=True)
    [file] = files
    assert file.read_bytes() == b"audio"
    assert asked == []
    info = ("abcdefghijk", 186.0, "Paper Moons", "Lumen Vale", THUMB)
    assert events == [Resolved(effect, str(file), *info) for effect in (NEXT, DECK)]


@pytest.mark.parametrize("data", [None, b""])
def test_a_failed_or_empty_download_can_retry(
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


def test_manual_play_keeps_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    effect = Resolve(REF, lane="deck.load")
    run.resolve(effect, events.append)
    assert events == [Resolved(effect, STREAM)]
    assert files == []


def test_both_failures_give_one_reply(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files = plant_download(monkeypatch, None)
    asked = plant_ask(monkeypatch, children.SourceFailed("403"))
    events: list[Event] = []
    run.resolve(DECK, events.append)
    report = capsys.readouterr().err
    assert report.startswith("autoplay: SourceFailed preparing abcdefghijk")
    assert events == [ResolveFailed(DECK, "403")]
    assert len(files) == len(asked) == 1


def test_replacements_keep_the_playing_track(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    events: list[Event] = []
    run.resolve(NEXT, events.append)
    for letter in "bcd":
        effect = replace(NEXT, ref=f"youtube:{letter * 11}", on_air=REF)
        run.resolve(effect, events.append)
    playing, removed, *recent = files
    assert playing.is_file() and all(file.is_file() for file in recent)
    assert not removed.parent.exists()
    run.resolve(replace(DECK, ref="youtube:ccccccccccc"), events.append)
    run.resolve(replace(DECK, ref="youtube:eeeeeeeeeee"), events.append)
    assert recent[0].exists() and not playing.parent.exists()
