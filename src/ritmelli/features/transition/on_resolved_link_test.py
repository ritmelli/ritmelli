from dataclasses import replace

import pytest

from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    DeckHandedOver,
    LoadDeck,
    PrepareTransition,
    TransitionPlanned,
)
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import TEMPO
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

URL = "https://soundcloud.com/artist/track"
LINK = f"youtube:{URL}"
ID = "abcdefghijk"
LIVE = f"youtube:https://www.youtube.com/live/{ID}?si=x"
SAVED = Record(
    "1234567890", "Three", 200.0, "1234567890", None, None, "2026-01-01", lufs=-6.0
)
HEARD = (VideoLoudness(LINK, -14.3),)
QUEUE = QueueState(items=(Entry("q2", LINK, "Three", tempo=TEMPO),))
FOUND = Resolved(Resolve(LINK, lane="transition.next"), "memory:three", "1234567890")
FINDING = TransitionState(stage="finding", qid="q2")
PLANNING = TransitionState(stage="planning", qid="q2")


@pytest.mark.parametrize(
    ("library", "lufs"),
    [
        (LibraryState(shelf=(SAVED,), loudness=HEARD), -6.0),
        (LibraryState(loudness=HEARD), -14.3),
    ],
)
def test_a_next_link_of_another_site_prepares_with_the_loudness_of_its_record_or_link(
    library: LibraryState, lufs: float
) -> None:
    state = State().put(library).put(QUEUE).put(FINDING)
    load = LoadDeck("memory:three", 0.0, False, lufs, "youtube:1234567890")
    assert resolved(state, FOUND) == Outcome(
        state.put(PLANNING), effects=(PrepareTransition(load, lane="transition.plan"),)
    )


def test_a_next_link_of_another_site_comes_on_air_with_the_tag_of_its_load() -> None:
    on_air = PlaybackState(Track("mock:one", "One", 240.0), "playing")
    found = resolved(State().put(QUEUE).put(FINDING).put(on_air), FOUND)
    (preparing,) = [e for e in found.effects if isinstance(e, PrepareTransition)]
    planned = transition_planned(found.state, TransitionPlanned(preparing, PLAN))
    (arm,) = [e for e in planned.effects if isinstance(e, ArmTransition)]
    handed = deck_handed_over(planned.state, DeckHandedOver(arm, 9, 0.5, 235.0))
    adopted = AdoptDeck("youtube:1234567890", lane="deck.load")
    asked = SimilarAsked(new_track=True, track=LINK, video="youtube:1234567890")
    assert (handed.effects, handed.events[-1]) == ((adopted,), asked)
    assert handed.state[PlaybackState].track == Track(LINK, "Three", video=FOUND.id)
    saved = replace(LINKED, tempo=TEMPO)
    other = replace(SAVED, youtube_id="1234567891", tempo=replace(TEMPO, start=120))
    state = State().put(QUEUE).put(FINDING).put(on_air)
    for record in (saved, other, replace(other, tempo=None)):
        shelf = (saved, other) if record == other else (saved,)
        linked = state.put(LibraryState(shelf, (replace(GOT, id=LINK),)))
        armed, hand = arm_link(linked, replace(FOUND, id=record.youtube_id))
        track = deck_handed_over(armed, hand).state[PlaybackState].track
        assert track and (track.video, track.tempo) == (record.youtube_id, record.tempo)


def arm_link(state: State, stream: Resolved) -> tuple[State, DeckHandedOver]:
    found = resolved(state, stream)
    (preparing,) = [e for e in found.effects if isinstance(e, PrepareTransition)]
    planned = transition_planned(found.state, TransitionPlanned(preparing, PLAN))
    (arm,) = [e for e in planned.effects if isinstance(e, ArmTransition)]
    return planned.state, DeckHandedOver(arm, 9, 0.5, 235.0)


def test_a_next_live_link_goes_on_air_with_the_video_of_its_stream() -> None:
    on_air = PlaybackState(Track("mock:one", "One", 240.0), "playing")
    state = State().put(QueueState(items=(Entry("q2", LIVE, "Live"),))).put(FINDING)
    stream = Resolved(Resolve(LIVE, lane="transition.next"), "memory:live", ID)
    found = resolved(state.put(on_air), stream)
    (preparing,) = [e for e in found.effects if isinstance(e, PrepareTransition)]
    planned = transition_planned(found.state, TransitionPlanned(preparing, PLAN))
    (arm,) = [e for e in planned.effects if isinstance(e, ArmTransition)]
    armed = planned.state.put(QueueState())
    handed = deck_handed_over(armed, DeckHandedOver(arm, 9, 0.5, 235.0)).state
    assert handed[PlaybackState].track == Track(LIVE, "Live", video=ID)


def test_a_next_pasted_link_takes_the_title_channel_and_length_of_its_stream() -> None:
    pasted, after = Entry("q2", LINK, URL), Entry("q3", "youtube:abcdefghijk", "Four")
    state = State().put(QueueState(items=(pasted, after))).put(FINDING)
    found = Resolved(FOUND.of, "memory:three", None, 213.0, "Three", "Artist")
    told = Entry("q2", LINK, "Three", 213.0, "Artist")
    assert resolved(state, found).state[QueueState].items == (told, after)
