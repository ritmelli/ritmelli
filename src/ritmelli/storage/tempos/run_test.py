import json
from pathlib import Path

import pytest

from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.kernel import Event, State
from ritmelli.storage.album_tracks.run_test import written
from ritmelli.storage.effects import SaveTempos
from ritmelli.storage.tempos import run

OLD = (
    '{"fixture0010": {"ini": 120.47, "fim": null},'
    ' "fixture0012": {"ini": null, "fim": 95.96}}'
)


def record(video: str, tempo: Tempo | None, /) -> Record:
    return Record(video, video, 200.0, video, None, None, "2026-12-01", tempo=tempo)


def test_the_old_and_the_new_file_open_together_and_a_record_takes_its_video_tempo(
    tmp_path: Path,
) -> None:
    rows = [{"ref": "youtube:fixture0010", "tempo": {"start": 96.0, "end": 96.5}}]
    new = json.dumps({"version": 1, "analyzed": rows})
    written(tmp_path, {"andamentos.json": OLD, "tempos.json": new})
    shelf = (record("fixture0010", None),)
    state, notes = run.opened(tmp_path, State().put(LibraryState(shelf=shelf)))
    found = (
        VideoTempo("youtube:fixture0012", Tempo(None, 95.96)),
        VideoTempo("youtube:fixture0010", Tempo(96.0, 96.5)),
    )
    measured = (record("fixture0010", Tempo(96.0, 96.5)),)
    opened = (state[AutoplayState].analyzed, state[LibraryState].shelf, notes)
    assert opened == (found, measured, ())

    later = (*found, VideoTempo("youtube:fixture0016", Tempo(None, None)))
    run.save_tempos(SaveTempos(later), list[Event]().append)
    again, _ = run.opened(tmp_path, State())
    assert again[AutoplayState].analyzed == later


def test_a_new_tempo_file_that_does_not_open_blocks_every_save_over_it(
    tmp_path: Path,
) -> None:
    new = '{"version": 2, "analyzed": []}'
    written(tmp_path, {"tempos.json": new})
    state, notes = run.opened(tmp_path, State())
    blocked = (
        "library/tempos.json does not open (its version 2 is newer than 1): none of"
        " its tempos come in this run, it is kept as it is, and none is saved"
    )
    assert (state[AutoplayState], notes) == (AutoplayState(), (blocked,))
    with pytest.raises(RuntimeError) as refused:
        run.save_tempos(SaveTempos(()), list[Event]().append)
    assert str(refused.value) == blocked
