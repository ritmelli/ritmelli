import json
from pathlib import Path

import pytest

from ritmelli.features.library.state import LibraryState, VideoLoudness
from ritmelli.kernel import Event, State
from ritmelli.storage.album_tracks.run_test import written
from ritmelli.storage.effects import SaveLoudness
from ritmelli.storage.loudness import run

OLD = '{"fixture0010": -7.9, "fixture0012": -11.2}'
OPENED = (
    VideoLoudness("youtube:fixture0010", -7.9),
    VideoLoudness("youtube:fixture0012", -11.2),
)


def test_the_old_and_the_new_file_open_together_and_a_save_writes_the_new_one(
    tmp_path: Path,
) -> None:
    rows = [{"ref": "youtube:fixture0010", "lufs": -10.5}]
    new = json.dumps({"version": 1, "loudness": rows})
    written(tmp_path, {"sonoridades.json": OLD, "loudness.json": new})
    state, notes = run.opened(tmp_path, State())
    found = (OPENED[1], VideoLoudness("youtube:fixture0010", -10.5))
    assert (state[LibraryState].loudness, notes) == (found, ())

    later = (*found, VideoLoudness("youtube:fixture0016", -6.3))
    run.save_loudness(SaveLoudness(later), list[Event]().append)
    again, _ = run.opened(tmp_path, State())
    here = tmp_path / "library"
    old = (here / "sonoridades.json").read_text(encoding="utf-8")
    version = json.loads((here / "loudness.json").read_bytes())["version"]
    assert (again[LibraryState].loudness, old, version) == (later, OLD, 1)


def test_a_new_file_that_does_not_open_blocks_every_save_over_it(
    tmp_path: Path,
) -> None:
    text = '{"version": 1, "loudness": [{"ref": "youtube:fixture0012"}]}'
    written(tmp_path, {"sonoridades.json": OLD, "loudness.json": text})
    state, notes = run.opened(tmp_path, State())
    blocked = (
        "library/loudness.json does not open (The argument loudness.lufs is"
        " missing.): none of its loudness measures come in this run, it is kept"
        " as it is, and none is saved"
    )
    assert (state[LibraryState].loudness, notes) == (OPENED, (blocked,))
    with pytest.raises(RuntimeError) as refused:
        run.save_loudness(SaveLoudness(OPENED), list[Event]().append)
    new = (tmp_path / "library" / "loudness.json").read_text(encoding="utf-8")
    assert (str(refused.value), new) == (blocked, text)
