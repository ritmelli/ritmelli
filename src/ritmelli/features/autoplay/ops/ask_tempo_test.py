from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.ask_tempo import ask_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Hit, Resolve, Similar

DECK = PlaybackState(Track("youtube:deck0000001", "Deck", 240.0), "playing")
CHOSEN = Entry("q1", "youtube:chosen00001", "Chosen", 200.0)
CLIP = Entry("q2", "youtube:clip0000001", "Clip", 210.0, similar=True, kind="video")
SONG = Entry("q3", "youtube:song0000001", "Song", 230.0, similar=True, kind="song")
QUEUE = QueueState(items=(CHOSEN, CLIP, SONG))
DECK_DONE = (VideoTempo("youtube:deck0000001", Tempo(120.0, None)),)
CHOSEN_DONE = (*DECK_DONE, VideoTempo(CHOSEN.ref, Tempo(121.0, None)))
CLIP_FAILED = (Similar(Hit(CLIP.ref, "Clip", 210.0, None, None), "video"),)
CLIP_ANSWERED = (VideoAlbumTrack(CLIP.ref, None),)
QUEUE_DONE = (*CHOSEN_DONE, VideoTempo(SONG.ref, Tempo(122.0, None)))
AHEAD = Similar(Hit("youtube:ahead000001", "Ahead", 220.0, None, None), "video")
AFTER = Entry("", "youtube:after000001", "After", 240.0)
LISTED = (AHEAD, Similar(Hit(AFTER.ref, "After", 240.0, None, None), "song"))


@pytest.mark.parametrize(
    ("autoplay", "asked"),
    [
        (AutoplayState(analyzed=CHOSEN_DONE), SONG),
        (AutoplayState(analyzed=CHOSEN_DONE, failed_lookups=CLIP_FAILED), CLIP),
        (AutoplayState(analyzed=CHOSEN_DONE, looked_up=CLIP_ANSWERED), CLIP),
        (AutoplayState(analyzed=DECK_DONE), CHOSEN),
        (AutoplayState(found=LISTED, analyzed=QUEUE_DONE), AFTER),
    ],
)
def test_the_chain_skips_a_similar_clip_whose_album_lookup_has_not_answered(
    autoplay: AutoplayState, asked: Entry
) -> None:
    settled = replace(autoplay, settled=True)
    start = State().put(DECK).put(QUEUE).put(settled)
    after = start.put(
        replace(settled, analyzing=asked.ref, analyzing_duration=asked.duration)
    )
    resolve = Resolve(asked.ref, lane="autoplay.tempo")
    assert ask_tempo(start) == Outcome(after, effects=(resolve,))


def test_while_the_transition_is_planned_it_only_looks_again_in_1_s() -> None:
    start = State().put(DECK).put(QUEUE).put(AutoplayState(settled=True))
    planning = start.put(TransitionState(stage="planning"))
    again = Wait(1.0, lane="autoplay.tempo")
    assert ask_tempo(planning) == Outcome(planning, effects=(again,))
