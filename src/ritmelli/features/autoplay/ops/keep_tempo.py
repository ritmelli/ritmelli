from dataclasses import replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.kernel import Outcome, Result, State
from ritmelli.storage.effects import SaveShelf, SaveTempos


def keep_tempo(state: State, video: str, tempo: Tempo | None, /) -> Outcome[Result]:
    autoplay, library = state[AutoplayState], state[LibraryState]
    others = (each for each in autoplay.analyzed if each.ref != video)
    now = VideoTempo(video, tempo)
    analyzed = rows_to_keep(state, (*others, now))
    by_id = (each for each in analyzed if "://" not in each.ref)
    saved = SaveTempos(tuple(each for each in by_id if each.tempo is not None))
    kept = state.put(replace(autoplay, analyzed=analyzed))
    shelf = take_tempos(library.shelf, (now,))
    if shelf == library.shelf:
        return Outcome(kept, effects=(saved,))
    taken = kept.put(replace(library, shelf=shelf))
    return Outcome(taken, effects=(saved, SaveShelf(shelf)))
