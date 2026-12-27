from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.window.state import WindowState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.health.wrong_on_deck import wrong_on_deck
from ritmelli.kernel import Constant

UNASKED_SOUND_S = Constant(
    3.0,
    "s",
    why="A pause and a stop reach the sound at once, and an app that closes with"
    " nothing stuck stops it before this.",
)


def _sounds(now: Look, before: Look, /) -> Wrong | None:
    return wrong_on_deck(now) if now.meter.seconds != before.meter.seconds else None


@rule("playback.sounds_while_paused", after=UNASKED_SOUND_S, opens=1)
def sounds_while_paused(now: Look, before: Look, /) -> Wrong | None:
    paused = now.state[PlaybackState].status == "paused"
    return _sounds(now, before) if paused else None


@rule("playback.sounds_while_stopped", after=UNASKED_SOUND_S, opens=1)
def sounds_while_stopped(now: Look, before: Look, /) -> Wrong | None:
    stopped = now.state[PlaybackState].status in ("idle", "ended")
    closing = now.state[WindowState].closing
    return _sounds(now, before) if stopped and not closing else None


@rule("playback.sounds_while_closing", after=UNASKED_SOUND_S, opens=1)
def sounds_while_closing(now: Look, before: Look, /) -> Wrong | None:
    return _sounds(now, before) if now.state[WindowState].closing else None
