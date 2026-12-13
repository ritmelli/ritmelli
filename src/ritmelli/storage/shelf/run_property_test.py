import random
from dataclasses import asdict, replace
from pathlib import Path

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveShelf
from ritmelli.storage.legacy.library import OLD_NAMES
from ritmelli.storage.shelf import run


def test_every_unknown_key_file_and_aside_row_comes_back_and_the_old_names_go(
    tmp_path: Path,
) -> None:
    draw = random.Random(4821)
    pools: dict[str, tuple[Json, ...]] = {
        "last_pos": (0.0, 83.4, 512.25),
        "rapido": (True, False),
        "capa_procurada": (True, False),
        "ytm_titulo": (None, "Album"),
        "ytm_artista": (None, "Artist"),
        "thumb_video": (None, "https://example.invalid/t.jpg"),
        "file": ("fixture.webm", "fixture.m4a"),
    }
    renamed = (
        "last_position",
        "quick",
        "cover_looked_up",
        "album_title",
        "album_artist",
        "video_thumb",
    )
    disk.write(
        tmp_path / "blank.json", asdict(Record("", "", None, None, None, None, ""))
    )
    blank = disk.read(tmp_path / "blank.json")
    assert isinstance(blank, dict)
    unset = {name: value for name, value in blank.items() if name not in renamed}
    unknown: list[Json] = ["", "Café", -7, 2.5, True, None, [1, "a"], {"b": [{}]}]
    old: list[Json] = []
    expected: list[Json] = []
    for n in range(200):
        row: dict[str, Json] = {"id": f"fixture{n:04d}", "title": "T", "added": "2000"}
        row |= {name: draw.choice(pool) for name, pool in pools.items()}
        for name in draw.sample(("cue", "mood", "rank"), draw.randint(0, 3)):
            row[name] = draw.choice(unknown)
        old.append(row)
        moved = {OLD_NAMES.get(name, name): value for name, value in row.items()}
        expected.append(unset | moved | {"title": f"T {n}", "last_position": float(n)})
    untitled: list[Json] = [{"id": f"aside{n}", "added": "2000"} for n in range(5)]
    aside: list[Json] = [{"id": 7}, {"title": "T"}, "loose", [1], None, *untitled]
    library = tmp_path / "library" / "library.json"
    disk.write(library, old)
    shelf_file = tmp_path / "library" / "shelf.json"
    disk.write(shelf_file, {"version": 1, "records": aside, "imported": []})
    before = library.read_bytes()
    state, _ = run.opened(tmp_path, State())
    shelf = tuple(
        replace(record, title=f"T {n}", last_position=float(n))
        for n, record in enumerate(state[LibraryState].shelf)
    )
    events: list[Event] = []
    run.save_shelf(SaveShelf(shelf), events.append)

    assert disk.read(shelf_file) == {
        "version": 1,
        "records": [*expected, *aside],
        "imported": [f"fixture{n:04d}" for n in range(200)],
    }
    assert library.read_bytes() == before
