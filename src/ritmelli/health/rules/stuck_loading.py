from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.origin_fields import origin_fields
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel import Constant

STUCK_LOADING_S = Constant(
    75.0,
    "s",
    why="A slow load that still plays ends before this: another address ahead of it,"
    " its own, the first read, the start of its download, the first read of that and"
    " the whole file.",
)


@rule("playback.stuck_loading", after=STUCK_LOADING_S, opens=1)
def stuck_loading(now: Look, _before: Look, /) -> Wrong | None:
    deck, downloads = now.state[PlaybackState], now.state[LibraryState].downloads
    track = deck.track if deck.status == "loading" and deck.starting else None
    if track is None:
        return None
    running = (each for each in downloads if each.status == "running")
    saved = next((each.progress for each in running if each.id == track.ref), None)
    fields = {
        **origin_fields(track),
        "recommended": track.similar,
        "sent_to_sound": deck.load_sent,
        "saving": saved is not None,
        "saved": round(saved or 0.0, 2),
    }
    return Wrong((track.ref, saved), fields, counts=saved is None)
