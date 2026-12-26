from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveTurned

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"


def test_a_file_is_unsaved_from_the_save_that_fails_to_the_one_that_works() -> None:
    state, unsaved = State(), list[tuple[str, ...]]()
    for file, failing in (
        (SHELF, True),
        (SETTINGS, True),
        (SHELF, False),
        (SETTINGS, False),
    ):
        state = save_turned(state, SaveTurned(file, failing)).state
        unsaved.append(state[LibraryState].unsaved)
    assert unsaved == [(SHELF,), (SHELF, SETTINGS), (SETTINGS,), ()]
