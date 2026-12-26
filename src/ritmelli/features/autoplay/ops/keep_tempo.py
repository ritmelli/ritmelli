from dataclasses import replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.kernel import Outcome, Result, State
from ritmelli.storage.effects import SaveShelf, SaveTempos


def _is_saved(row: VideoTempo, /) -> bool:
    return "://" not in row.ref and row.tempo is not None


def keep_tempo(state: State, video: str, tempo: Tempo | None, /) -> Outcome[Result]:
    autoplay, library = state[AutoplayState], state[LibraryState]
    now = VideoTempo(video, tempo)
    rows = (*(each for each in autoplay.analyzed if each.ref != video), now)
    lasting = tuple(each for each in rows if _is_saved(each))
    newest = rows_to_keep(state, lasting, now) if _is_saved(now) else lasting
    left = {*lasting} - {*newest}
    analyzed = tuple(each for each in rows if each not in left)
    saved = SaveTempos(newest)
    kept = state.put(replace(autoplay, analyzed=analyzed))
    shelf = take_tempos(library.shelf, (now,))
    if shelf == library.shelf:
        return Outcome(kept, effects=(saved,))
    taken = kept.put(replace(library, shelf=shelf))
    return Outcome(taken, effects=(saved, SaveShelf(shelf)))
