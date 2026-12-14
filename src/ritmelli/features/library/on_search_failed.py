from ritmelli.features.library.on_tracks_found import Found
from ritmelli.features.library.ops.youtube_check import youtube_check
from ritmelli.kernel import Outcome, Rejected, State, on
from ritmelli.sources.effects import SearchFailed


@on(SearchFailed)
def search_failed(state: State, event: SearchFailed, /) -> Outcome[Found]:
    refused = Rejected("search.failed", detail=event.reason)
    return Outcome(state, effects=(youtube_check(),), rejected=refused)
