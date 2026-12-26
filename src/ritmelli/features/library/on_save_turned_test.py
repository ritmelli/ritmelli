from dataclasses import fields, replace

from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import (
    Download,
    LibraryState,
    Record,
    VideoLoudness,
)
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveTurned

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"
LIBRARY = LibraryState(
    shelf=(Record("r1", "One", None, None, None, None, "2000"),),
    downloads=(Download("d1", "download", "Two", "done", 1.0, None, "r1", False, 0.0),),
    unread=(SHELF,),
    listen_ref="shelf:r1",
    listen_from=1.0,
    listen_left=2.0,
    analyzed=("r1",),
    analyzing="r2",
    loudness=(VideoLoudness("youtube:v1", -9.0),),
    youtube_down=True,
    channels_asked=("v1",),
)


def test_a_file_is_unsaved_until_a_save_works_and_nothing_else_of_the_state_changes() -> (
    None
):
    empty = LibraryState()
    same = {
        each.name
        for each in fields(LIBRARY)
        if getattr(LIBRARY, each.name) == getattr(empty, each.name)
    }
    assert same == {"unsaved"}
    start = State().put(MixState(volume=0.2))
    state = start.put(LIBRARY)
    for file, failing, unsaved in (
        (SHELF, True, (SHELF,)),
        (SETTINGS, True, (SHELF, SETTINGS)),
        (SHELF, False, (SETTINGS,)),
        (SETTINGS, False, ()),
    ):
        done = save_turned(state, SaveTurned(file, failing))
        assert done == Outcome(start.put(replace(LIBRARY, unsaved=unsaved)))
        state = done.state
