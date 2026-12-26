from pathlib import Path

from ritmelli.diagnostics.calls_test import Told
from ritmelli.health.episode import Episode
from ritmelli.health.episode_test import look
from ritmelli.health.rule import rules
from ritmelli.health.rules.shelf_gone import shelf_gone
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.shelf import run

NONE = dict.fromkeys(("shown", "here", "other", "missing", "unread", "old_folder"), 0)
SECRET = {"title": "Nome Secreto", "channel": "fulano", "youtube_id": "dQw4w9WgXcQ"}


def records(count: int, /) -> list[Json]:
    return [{"id": f"dQw4w9WgXcQ{n}", "added": "2000", **SECRET} for n in range(count)]


def new_file(folder: Path, rows: list[Json], /, imported: int = 0) -> Path:
    ids: list[Json] = [f"dQw4w9WgXcQ{n}" for n in range(imported)]
    path = folder / "library" / "shelf.json"
    disk.write(path, {"version": 1, "records": rows, "imported": ids})
    return path


def old_file(folder: Path, rows: list[Json], /) -> Path:
    disk.write(path := folder / "library" / "library.json", rows)
    return path


def cut(path: Path, /) -> None:
    path.write_bytes(path.read_bytes()[:-1])


def watch(folder: Path, state: State | None = None, /) -> None:
    """The first look at the app that opened this folder, and one at an empty app."""
    state = state or run.opened(folder, State())[0]
    [found] = [each for each in rules if each.check is shelf_gone]
    episode = Episode(found)
    first, then = (
        look(at, seen)._replace(data_folder=folder)
        for at, seen in ((0.0, state), (1.0, State()))
    )
    episode.see(first, first)
    episode.see(then, first)


def told(recorded: Told, /) -> list[tuple[str, str, dict[str, int]]]:
    lines = [(each["kind"], each["code"], each["numbers"]) for each in recorded]
    recorded.clear()
    return lines


def opened(**counts: int) -> tuple[str, str, dict[str, int]]:
    return "reason", "library.opened", NONE | counts


def gone(**counts: int) -> list[tuple[str, str, dict[str, int]]]:
    return [opened(**counts), ("health", "library.shelf_gone", NONE | counts)]


def test_an_empty_shelf_is_told_when_the_other_folder_has_the_records(
    recorded: Told, tmp_path: Path
) -> None:
    ritmelli, vitrola = tmp_path / "Ritmelli", tmp_path / "Vitrola"
    old_file(vitrola, records(36))
    watch(ritmelli)
    assert told(recorded) == gone(other=36)
    cut(old_file(vitrola, records(36)))
    watch(ritmelli)
    assert told(recorded) == gone(unread=1)


def test_a_file_that_did_not_open_is_told_with_what_the_other_file_shows(
    recorded: Told, tmp_path: Path
) -> None:
    folder = tmp_path / "Ritmelli"
    old_file(folder, [*records(2), {"id": "a", "title": 7}])
    cut(path := new_file(folder, records(5)))
    watch(folder)
    assert told(recorded) == gone(shown=2, here=3, missing=1, unread=1)
    disk.write(path, {"version": 1, "records": records(5), "imported": [[]]})
    watch(folder)
    assert told(recorded) == gone(shown=2, here=6, missing=4, unread=1)
    new_file(folder, records(5))
    cut(old_file(folder, records(2)))
    watch(folder)
    assert told(recorded) == gone(shown=5, here=5, unread=1)


def test_a_record_the_app_refuses_to_show_is_missing(
    recorded: Told, tmp_path: Path
) -> None:
    folder = tmp_path / "Ritmelli"
    refused: list[Json] = [{"id": "a", "title": 7}, {"id": 7, **SECRET}, "loose"]
    new_file(folder, [*records(7), *refused])
    watch(folder)
    assert told(recorded) == gone(shown=7, here=10, missing=3)
    path = old_file(folder, records(7))
    state, _ = run.opened(folder, State())
    cut(path)
    watch(folder, state)
    assert told(recorded) == gone(shown=7, here=10, missing=3, unread=1)
    new_file(folder, records(7))
    old_file(folder, [*records(8), *refused])
    watch(folder)
    assert told(recorded) == gone(shown=8, here=9, missing=1)


def test_a_shelf_that_shows_all_it_has_is_only_counted(
    recorded: Told, tmp_path: Path
) -> None:
    folder, other = tmp_path / "Ritmelli", tmp_path / "Vitrola"
    watch(folder)
    old_file(folder, records(36))
    new_file(folder, records(36), imported=36)
    watch(folder)
    new_file(folder, records(35), imported=36)
    watch(folder)
    new_file(other, records(4))
    new_file(folder, [], imported=36)
    watch(folder)
    (folder / "library" / "library.json").unlink()
    new_file(folder, records(3))
    watch(folder)
    old_file(other, records(36))
    watch(other)
    assert told(recorded) == [
        opened(),
        opened(shown=36, here=36),
        opened(shown=35, here=35),
        opened(other=4),
        opened(shown=3, here=3, other=4),
        opened(shown=36, here=36, other=3, old_folder=1),
    ]


def test_a_file_that_opened_for_the_app_and_is_held_now_is_only_counted(
    recorded: Told, tmp_path: Path
) -> None:
    folder = tmp_path / "Ritmelli"
    new_file(tmp_path / "Vitrola", records(4))
    old, new = old_file(folder, records(36)), new_file(folder, [], imported=36)
    state, _ = run.opened(folder, State())
    cut(new)
    watch(folder, state)
    cut(old)
    watch(folder, state)
    assert told(recorded) == [
        opened(here=36, other=4, unread=1),
        opened(other=4, unread=2),
    ]
