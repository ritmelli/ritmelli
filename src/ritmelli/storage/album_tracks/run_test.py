import json
from pathlib import Path

import pytest

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.kernel import Event, State
from ritmelli.sources.effects import AlbumTrack
from ritmelli.storage.album_tracks import run
from ritmelli.storage.effects import SaveAlbumTracks

OLD = '{"fixture0010": null, "fixture0012": null}'
OPENED = (
    VideoAlbumTrack("youtube:fixture0010", None),
    VideoAlbumTrack("youtube:fixture0012", None),
)
SONG = AlbumTrack("youtube:album000001", "Song", "Artist", "https://c.example/1", 199.0)
BAD_JSON = "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"


def written(tmp_path: Path, files: dict[str, str], /) -> None:
    here = tmp_path / "library"
    here.mkdir()
    for name, text in files.items():
        (here / name).write_text(text, encoding="utf-8")


def test_the_old_and_the_new_file_open_together_and_a_save_writes_the_new_one(
    tmp_path: Path,
) -> None:
    song = {
        "ref": "youtube:album000001",
        "title": "Song",
        "artist": "Artist",
        "cover": "https://c.example/1",
        "duration": 199.0,
    }
    rows = [{"ref": "youtube:fixture0010", "track": song}]
    new = json.dumps({"version": 1, "looked_up": rows})
    written(tmp_path, {"versoes_audio.json": OLD, "album_tracks.json": new})
    state, notes = run.opened(tmp_path, State())
    found = (OPENED[1], VideoAlbumTrack("youtube:fixture0010", SONG))
    assert (state[AutoplayState].looked_up, notes) == (found, ())

    later = (*found, VideoAlbumTrack("youtube:fixture0016", None))
    run.save_album_tracks(SaveAlbumTracks(later), list[Event]().append)
    again, _ = run.opened(tmp_path, State())
    assert again[AutoplayState].looked_up == later


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("{", BAD_JSON),
        ('{"version": 2, "looked_up": []}', "its version 2 is newer than 1"),
        (
            '{"version": 1, "looked_up": [{"ref": "youtube:fixture0012"}]}',
            "The argument looked_up.track is missing.",
        ),
    ],
)
def test_a_new_file_that_does_not_open_blocks_every_save_over_it(
    text: str, reason: str, tmp_path: Path
) -> None:
    written(tmp_path, {"versoes_audio.json": OLD, "album_tracks.json": text})
    state, notes = run.opened(tmp_path, State())
    blocked = (
        f"library/album_tracks.json does not open ({reason}): none of its album"
        " tracks come in this run, it is kept as it is, and none is saved"
    )
    assert (state[AutoplayState].looked_up, notes) == (OPENED, (blocked,))
    with pytest.raises(RuntimeError) as refused:
        run.save_album_tracks(SaveAlbumTracks(OPENED), list[Event]().append)
    assert str(refused.value) == blocked


@pytest.mark.parametrize(
    ("text", "reason"), [("{", BAD_JSON), ("[]", "it is not a JSON object")]
)
def test_an_old_file_that_does_not_open_gives_a_note_and_no_album_track(
    text: str, reason: str, tmp_path: Path
) -> None:
    written(tmp_path, {"versoes_audio.json": text})
    state, notes = run.opened(tmp_path, State())
    note = (
        f"library/versoes_audio.json does not open ({reason}): none of its album"
        " tracks come in this run, and it is kept as it is"
    )
    assert (state[AutoplayState], notes) == (AutoplayState(), (note,))
