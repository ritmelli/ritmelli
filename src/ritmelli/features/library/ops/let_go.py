from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import State
from ritmelli.storage.effects import DeleteAudio


def let_go(state: State, record: str, /) -> tuple[DeleteAudio, ...]:
    library, ref = state[LibraryState], f"shelf:{record}"
    can_come_back = record in {each.record.id for each in library.removed}
    if can_come_back or played(state, ref) or library.analyzing == record:
        return ()
    return (DeleteAudio(record, in_use(state, ref)),)
