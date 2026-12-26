from dataclasses import replace

import pytest

from ritmelli.audio.effects import AdoptDeck, LoadDeck, LoudnessMeasured
from ritmelli.features.library.on_loudness_measured import loudness_measured
from ritmelli.features.library.ops.lufs_of_test import LINK
from ritmelli.features.library.ops.rows_to_keep_test import FULL
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveLoudness, SaveShelf

SAVED = Record("1234567890", "Three", 240.0, "1234567890", None, None, "2000-01-01")
TAGGED = LoadDeck("https://e.com/3", 0.0, False, None, "youtube:1234567890")
DECK = PlaybackState(Track(LINK, "Three"), "playing")


@pytest.mark.parametrize(
    ("of", "video"),
    [
        (TAGGED, "youtube:1234567890"),
        (AdoptDeck("youtube:1234567890"), "youtube:1234567890"),
        (AdoptDeck(), LINK),
    ],
)
def test_a_measure_of_a_link_goes_under_the_tag_of_its_load_or_else_its_ref(
    of: LoadDeck | AdoptDeck, video: str
) -> None:
    start = State().put(LibraryState()).put(DECK)
    loudness = (VideoLoudness(video, -14.3),)
    assert loudness_measured(start, LoudnessMeasured(of, -14.26)) == Outcome(
        start.put(LibraryState(loudness=loudness)), effects=(SaveLoudness(loudness),)
    )


def test_a_measure_of_a_link_saved_on_the_shelf_goes_to_its_record() -> None:
    start = State().put(LibraryState(shelf=(SAVED,))).put(DECK)
    shelf = (replace(SAVED, lufs=-14.26),)
    assert loudness_measured(start, LoudnessMeasured(TAGGED, -14.26)) == Outcome(
        start.put(LibraryState(shelf=shelf)), effects=(SaveShelf(shelf),)
    )


def test_the_oldest_loudness_past_the_limit_leaves_the_state_and_the_disk() -> None:
    oldest = FULL[0].removeprefix("youtube:")
    leveled = replace(SAVED, id=oldest, youtube_id=oldest, lufs=-20.0)
    library = LibraryState(shelf=(SAVED, leveled))
    only_here = VideoLoudness(f"youtube:{SAVED.youtube_id}", -20.0)
    old = tuple(VideoLoudness(ref, -20.0) for ref in FULL)
    start = State().put(replace(library, loudness=(only_here, *old))).put(DECK)
    loudness = (only_here, *old[1:], VideoLoudness(LINK, -14.3))
    assert loudness_measured(start, LoudnessMeasured(AdoptDeck(), -14.26)) == Outcome(
        start.put(replace(library, loudness=loudness)),
        effects=(SaveLoudness(loudness),),
    )
