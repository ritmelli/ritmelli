from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.kernel import Event
from ritmelli.sources import children, run, standby
from ritmelli.sources.effects import Resolved
from ritmelli.sources.run_find_test import SENT, plant_child_that_cannot_start
from ritmelli.sources.run_test import STREAM, plant_ask
from ritmelli.sources.standby_test import DECK, REF, plant_download


@pytest.mark.parametrize("damage", ("track", "path", "folder", "missing", "type"))
def test_rejected_files(monkeypatch: pytest.MonkeyPatch, damage: str) -> None:
    plant_download(monkeypatch, None)
    asked = plant_ask(monkeypatch, {"stream": STREAM})
    events: list[Event] = []
    paths: list[Path] = []

    def once(_name: str, request: dict[str, Any], *rest: Any) -> None:
        path = Path(request["folder"]) / "one.webm"
        paths.append(path)
        if damage == "folder":
            path.mkdir()
        else:
            path.write_bytes(b"audio")
        hit = SENT if damage == "track" else SENT | {"ref": REF}
        name = str(path) if damage == "path" else path.name
        result = {"file": name, "hit": hit}
        malformed = {"missing": {}, "type": {"hit": None}}
        rest[-1](malformed.get(damage, result))

    monkeypatch.setattr(children, "once", once)
    pop = standby.kept.pop

    def discard(ref: str) -> standby.Pending:
        assert standby.lock.locked()
        return pop(ref)

    monkeypatch.setattr(standby.kept, "pop", discard)
    run.resolve(DECK, lambda e: events.append(e))
    assert events == [Resolved(DECK, STREAM)] and len(asked) == 1
    assert not paths[0].parent.exists()


def test_launch_failure_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    plant_download(monkeypatch, None)
    plant_child_that_cannot_start(monkeypatch)
    plant_ask(monkeypatch, {"stream": STREAM})
    folder = standby.TemporaryDirectory()
    monkeypatch.setattr(standby, "TemporaryDirectory", Mock(return_value=folder))
    events: list[Event] = []
    run.resolve(DECK, events.append)
    assert events == [Resolved(DECK, STREAM)] and not Path(folder.name).exists()
