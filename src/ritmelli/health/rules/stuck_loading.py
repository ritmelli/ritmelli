from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel import Constant

STUCK_LOADING_S = Constant(
    55.0,
    "s",
    why="A slow load that still plays ends before this: another address ahead of it,"
    " its own, the first read, the file prepared ahead and the first read of that.",
)


@rule("playback.stuck_loading", after=STUCK_LOADING_S)
def stuck_loading(now: Look, _before: Look, /) -> Wrong | None:
    deck, downloads = now.state[PlaybackState], now.state[LibraryState].downloads
    track = deck.track if deck.status == "loading" else None
    if track is None:
        return None
    running = (each for each in downloads if each.status == "running")
    saved = next((each.progress for each in running if each.id == track.ref), None)
    origin = origin_of(track)
    fields = {
        "shelf": origin == "shelf",
        "youtube": origin == "youtube",
        "recommended": track.similar,
        "sent_to_sound": deck.load_sent,
        "saving": saved is not None,
        "saved": round(saved or 0.0, 2),
    }
    return Wrong((track.ref, saved), fields)
