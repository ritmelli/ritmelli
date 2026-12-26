from dataclasses import replace

from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveTurned

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"
RECORD = Record("r1", "One", None, None, None, None, "2000")


def test_a_file_is_unsaved_until_a_save_works_and_nothing_else_of_the_state_changes() -> (
    None
):
    library = LibraryState(shelf=(RECORD,), unread=(SHELF,), youtube_down=True)
    start = State().put(MixState(volume=0.2))
    state = start.put(library)
    for file, failing, unsaved in (
        (SHELF, True, (SHELF,)),
        (SETTINGS, True, (SHELF, SETTINGS)),
        (SHELF, False, (SETTINGS,)),
        (SETTINGS, False, ()),
    ):
        done = save_turned(state, SaveTurned(file, failing))
        assert done == Outcome(start.put(replace(library, unsaved=unsaved)))
        state = done.state
