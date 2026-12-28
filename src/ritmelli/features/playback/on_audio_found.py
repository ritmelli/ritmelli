from dataclasses import replace

from ritmelli.audio.effects import DrawWaveform, PlayQuickSound, SwapStream
from ritmelli.features.library.ops.heard_as import heard_as
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.play import QUICK
from ritmelli.features.playback.state import PlaybackState, QuickSound
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Constant, Outcome, Result, State, on
from ritmelli.storage.effects import AudioFound

QUICK_MOST = Constant(
    120.0,
    "s",
    why="A record put in the quick sounds by hand plays on top up to this long, as in"
    " v0.7.0.",
)
MOST = Constant(
    8,
    "sounds",
    why="As many quick sounds as the sound plays at once: a ninth stops the oldest.",
)


@on(AudioFound)
def audio_found(state: State, event: AudioFound, /) -> Outcome[Result]:
    if event.of.lane is None:
        return Outcome(state, reply_on=DrawWaveform(event.stream, find=event.of))
    if event.of.lane == "playback.swap":
        return _swapped(state, event)
    if state[WindowState].closing:
        return Outcome(state)
    shelf = state[LibraryState].shelf
    record = next(each for each in shelf if each.id == event.of.record)
    ref = f"shelf:{record.id}"
    seconds = QUICK_MOST if record.quick else QUICK
    deck = state[PlaybackState]
    play = deck.next_play
    on_top = (*deck.on_top, QuickSound(ref, record.title, play))[-int(MOST) :]
    deck = replace(deck, on_top=on_top, next_play=play + 1)
    sound = PlayQuickSound(event.stream, seconds, ref)
    return Outcome(state.put(deck), effects=(sound,))


def _swapped(state: State, event: AudioFound, /) -> Outcome[Result]:
    library, on_air = state[LibraryState], positioned(state)
    fetched = {
        each.id for each in library.downloads if each.record_id == event.of.record
    }
    overlap = state[TransitionState].stage == "overlap"
    if on_air is None or on_air.ref not in fetched or overlap:
        return Outcome(state)
    record = next(each for each in library.shelf if each.id == event.of.record)
    video = ref_by_video(on_air.ref, on_air.video)
    if video not in (on_air.ref, f"youtube:{record.youtube_id}"):
        return Outcome(state)
    ref = f"shelf:{record.id}"
    track = replace(
        record_track(state, record),
        similar=on_air.similar,
        seed_title=on_air.seed_title,
    )
    deck = replace(state[PlaybackState], track=track)
    swap = SwapStream(event.stream, record.duration)
    changed = DeckChanged(moved=False)
    return Outcome(
        heard_as(state.put(deck), on_air.ref, ref), effects=(swap,), events=(changed,)
    )
