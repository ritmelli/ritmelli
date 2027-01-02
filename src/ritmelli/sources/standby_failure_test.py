from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.sources import children, standby
from ritmelli.sources.prepare_test import EARLY
from ritmelli.sources.run_find_test import SENT, plant_child_that_cannot_start
from ritmelli.sources.standby_test import DECK, REF, empty_cache


@pytest.mark.parametrize("damage", ("track", "path", "folder", "missing", "type"))
def test_rejected_files(
    monkeypatch: pytest.MonkeyPatch, damage: str, recorded: list[dict[str, Any]]
) -> None:
    empty_cache(monkeypatch)
    paths: list[Path] = []

    def once(_name: str, request: dict[str, Any], *rest: Any) -> None:
        path = Path(request["folder"]) / "one.webm"
        paths.append(path)
        if damage == "folder":
            path.mkdir()
            stat = Path.stat
            directory = SimpleNamespace(st_mode=path.stat().st_mode, st_size=4096)

            def size(file: Path, **kwargs: Any) -> Any:
                return directory if file == path else stat(file, **kwargs)

            monkeypatch.setattr(Path, "stat", size)
        else:
            path.write_bytes(b"audio")
        hit = SENT if damage == "track" else SENT | {"ref": REF}
        name = str(path) if damage == "path" else path.name
        result = {"file": name, "hit": hit}
        malformed = {"missing": {}, "type": {"hit": None}}
        rest[-1](malformed.get(damage, result))

    monkeypatch.setattr(children, "once", once)
    pop = standby.kept.pop

    def discard(ref: str, *args: Any) -> standby.Pending | None:
        assert standby.lock.locked()
        return pop(ref, *args)

    monkeypatch.setattr(standby.kept, "pop", discard)
    assert standby.audio(DECK, REF[8:], lambda: None, None, retrying=False) is None
    assert not paths[0].parent.exists()
    how = "disk" if damage == "folder" else "malformed"
    assert [told["code"] for told in recorded] == [f"standby.{how}"]
    assert REF[8:] not in repr(recorded)


def test_launch_failure_cleans_up(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    empty_cache(monkeypatch)
    plant_child_that_cannot_start(monkeypatch)
    folder = standby.TemporaryDirectory()
    monkeypatch.setattr(standby, "TemporaryDirectory", Mock(return_value=folder))
    assert standby.audio(DECK, REF[8:], lambda: None, None, retrying=False) is None
    assert not Path(folder.name).exists()
    standby.prepare(EARLY, lambda: True)
    full = Mock(side_effect=OSError(28, "No space left on device"))
    monkeypatch.setattr(standby, "TemporaryDirectory", full)
    assert standby.audio(DECK, REF[8:], lambda: None, None, retrying=False) is None
    codes = [told["code"] for told in recorded]
    assert codes == ["standby.not_started", "standby.not_started", "standby.disk"]
    assert REF[8:] not in repr(recorded)
