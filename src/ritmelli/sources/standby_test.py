from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from ritmelli.sources import children, standby
from ritmelli.sources.effects import PrepareAudio, Resolve, Resolved
from ritmelli.sources.run_find_test import SENT, plant_once
from ritmelli.sources.run_test import THUMB

REF = "youtube:abcdefghijk"
NEXT = Resolve(REF, similar=True, lane="transition.next")
DECK = Resolve(REF, similar=True, lane="deck.load")


def empty_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(standby, "kept", OrderedDict[str, standby.Pending]())
    monkeypatch.setattr(standby, "evicted", {})
    monkeypatch.setattr(standby, "until_exit", [])


def plant_download(monkeypatch: pytest.MonkeyPatch, data: bytes | None) -> list[Path]:
    empty_cache(monkeypatch)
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

    monkeypatch.setattr(children, "once", once)
    return files


def prepared(effect: Resolve) -> Resolved | None:
    return standby.audio(effect, effect.ref[8:], lambda: None)


def test_the_deck_reuses_prepared_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    files = plant_download(monkeypatch, b"audio")
    make = standby.TemporaryDirectory
    with patch.object(standby, "TemporaryDirectory", wraps=make) as folder:
        events = [prepared(effect) for effect in (NEXT, DECK)]
    folder.assert_called_once_with(prefix="ritmelli-next-", ignore_cleanup_errors=True)
    [file] = files
    assert file.read_bytes() == b"audio"
    info = ("abcdefghijk", 186.0, "Paper Moons", "Lumen Vale", THUMB)
    assert events == [Resolved(effect, str(file), *info) for effect in (NEXT, DECK)]


@pytest.mark.parametrize("data", [None, b""])
def test_a_failed_or_empty_download_can_retry(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    data: bytes | None,
) -> None:
    files = plant_download(monkeypatch, data)
    assert prepared(NEXT) is None and prepared(DECK) is None
    assert len(files) == 2 and not any(file.parent.exists() for file in files)
    reason = "SourceFailed" if data is None else "FileNotFoundError"
    assert f"{reason} preparing abcdefghijk" in capsys.readouterr().err


def test_a_pending_download_releases_its_folder_after_eviction(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    empty_cache(monkeypatch)
    calls = plant_once(monkeypatch)
    monkeypatch.setattr(standby, "RECHECK", 0)

    def removed() -> None:
        raise children.SourceFailed("removed")

    for letter in "abcda":
        target = letter * 11
        effect = replace(NEXT, ref=f"youtube:{target}")
        assert standby.audio(effect, target, removed, start=lambda: None) is None
    folder = Path(calls[1][1]["folder"])
    assert len(calls) == 4 and folder.is_dir()
    with patch.object(standby, "lock") as guard:
        calls[1][-1](children.SourceFailed("gone"))
        guard.__enter__.assert_called_once()
    assert not folder.exists()
    calls[0][-1](children.SourceFailed("gone"))
    assert Path(calls[0][1]["folder"]).is_dir() and not caplog.records

    def evict() -> None:
        old = standby.kept.pop(REF)
        old.answer.set_result(children.SourceFailed("gone"))
        old.folder.cleanup()

    assert standby.audio(NEXT, REF[8:], evict, start=lambda: None) is None


@pytest.mark.parametrize("early", [False, True])
def test_replacements_keep_the_playing_track(
    monkeypatch: pytest.MonkeyPatch, early: bool
) -> None:
    files = plant_download(monkeypatch, b"audio")
    prepared(NEXT)
    for letter in "bcd":
        effect = replace(NEXT, ref=f"youtube:{letter * 11}", on_air=REF)
        if early:
            standby.prepare(PrepareAudio(effect.ref, REF), lambda: True)
        else:
            prepared(effect)
    playing, removed, *recent = files
    assert playing.is_file() and all(file.is_file() for file in recent)
    assert not removed.parent.exists()
    prepared(replace(DECK, ref="youtube:ccccccccccc"))
    prepared(replace(DECK, ref="youtube:eeeeeeeeeee"))
    assert recent[0].exists() and not playing.parent.exists()
