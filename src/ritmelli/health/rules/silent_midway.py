from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.origin_fields import of_a_file
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.health.wrong_on_deck import wrong_on_deck
from ritmelli.kernel import Constant

SILENT_MIDWAY_S = Constant(
    6.0,
    "s",
    why="A seek in a slow stream is silent for less: its first read has a limit.",
)


@rule("playback.silent_midway", after=SILENT_MIDWAY_S, opens=3)
def silent_midway(now: Look, before: Look, /) -> Wrong | None:
    playing = all(plays(each.state[PlaybackState]) for each in (before, now))
    if not playing or now.meter.frame == before.meter.frame:
        return None
    if now.meter.seconds != before.meter.seconds:
        return None
    return wrong_on_deck(now)._replace(alone=of_a_file(now.state))
