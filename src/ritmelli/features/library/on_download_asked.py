from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Outcome, Result, State, on


@on(DownloadAsked)
def download_asked(state: State, event: DownloadAsked, /) -> Outcome[Result]:
    state, effects = download(state, event.ref, event.label)
    return Outcome(state, effects=effects)
