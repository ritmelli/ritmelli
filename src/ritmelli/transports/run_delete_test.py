import json
from pathlib import Path

import pytest

from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_data_test import posted
from ritmelli.transports.run_test import cold, quiet

IDS = ("one", "two")
ROWS = [{"id": n, "title": n, "added": "2000", "file": f"{n}.webm"} for n in IDS]


@pytest.mark.parametrize("held", [False, True])
def test_a_record_deleted_while_it_plays_loses_its_file_as_the_app_closes_or_next_opens(
    held: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    for name in IDS:
        (library / f"{name}.webm").write_text(name, "utf-8")
    shelf_file = {"version": 1, "records": ROWS, "imported": []}
    (library / "shelf.json").write_text(json.dumps(shelf_file), "utf-8")
    happened: list[object] = []
    real = Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        playing = path.suffix == ".webm" and "sound stopped" not in happened
        if playing or (held and path.name == "one.webm"):
            raise PermissionError(13, "held")
        real(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    running = run.served(0)
    try:
        address = f"127.0.0.1:{running.port}"
        for name in IDS:
            posted(address, "play", {"id": name})
            posted(address, "delete", {"id": name})
    finally:
        running.close()
    note = "library/one.webm waits for the next start. [Errno 13] held\n"
    left = [path.name for path in library.glob("*.webm")]
    assert left == (["one.webm"] if held else [])
    assert capsys.readouterr().err == (note if held else "")
    held = False
    run.served(0).close()
    assert not [*library.glob("*.webm")]
