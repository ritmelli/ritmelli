from dataclasses import replace

from ritmelli.features.autoplay.ops.next_hour import left_to_add
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import AT_END
from ritmelli.features.playback.ops.filled import untitled
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, Outcome, Result, State
from ritmelli.sources.effects import FindSimilar

COUNT = Constant(50, "tracks", why="One radio of YouTube Music, as v0.7.0 asks.")
SHORTEST = Constant(60.0, "s", why="A shorter track is a jingle: v0.7.0 left it out.")
LONGEST = Constant(600.0, "s", why="A longer one is an hour-long mix or a live.")


def _deck_video(state: State, /) -> str | None:
    track = state[PlaybackState].track
    video = video_of(state, track.ref, track.video) if track else ""
    return video if VIDEO_KEY.fullmatch(video) else None


def radio_to_ask(state: State, /) -> str | None:
    autoplay = state[AutoplayState]
    if not autoplay.found:
        return autoplay.found_of or _deck_video(state)
    last = autoplay.last_similar
    return None if last == autoplay.found_of else last


def _title_to_come(state: State, /) -> bool:
    deck = state[PlaybackState]
    return deck.starting and deck.track is not None and untitled(deck.track)


def ask_similar(state: State, /) -> Outcome[Result]:
    autoplay, video = state[AutoplayState], radio_to_ask(state)
    queued = sum(each.similar for each in state[QueueState].items)
    if not autoplay.on or autoplay.asking_similar or video is None:
        return Outcome(state)
    if queued >= int(AT_END) or left_to_add(state) or _title_to_come(state):
        return Outcome(state)
    asked = FindSimilar(video, int(COUNT), SHORTEST, LONGEST, lane="autoplay.similar")
    return Outcome(state.put(replace(autoplay, asking_similar=True)), effects=(asked,))
