from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.ask_similar import ask_similar
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import FindSimilar, Hit, Similar

BASE = "youtube:chosen00001"
LAST = "youtube:similar0001"
USED = Similar(Hit("youtube:played00001", "Played", 200.0, "Played", None), "song")
DECK = PlaybackState(Track("youtube:deck0000001", "Deck"), "playing")
PLAYED = State().put(DECK).put(QueueState(played=(USED.hit.ref,)))


@pytest.mark.parametrize(
    ("autoplay", "radios"),
    [
        (AutoplayState(found_of=BASE, last_similar=LAST), (BASE,)),
        (AutoplayState(found=(USED,), found_of=BASE, last_similar=LAST), (LAST,)),
        (AutoplayState(found=(USED,), found_of=BASE), ()),
        (AutoplayState(found=(USED,), found_of=LAST, last_similar=LAST), ()),
        (AutoplayState(found_of=BASE, asking_similar=True), ()),
    ],
)
def test_the_base_is_asked_until_it_answers_then_the_last_similar_track_once(
    autoplay: AutoplayState, radios: tuple[str, ...]
) -> None:
    asked = ask_similar(PLAYED.put(autoplay)).effects
    lane = "autoplay.similar"
    assert asked == tuple(
        FindSimilar(each, 50, 60.0, 600.0, lane=lane) for each in radios
    )


def test_a_link_asks_no_radio_while_it_loads_until_its_title_comes() -> None:
    link = Track("youtube:linked00001", "https://youtu.be/linked00001")
    loads = PlaybackState(link, "loading", starting=True)
    named = replace(loads, track=replace(link, title="Linked"))
    start = State().put(AutoplayState(found_of=link.ref))
    plays, empty = replace(loads, starting=False), replace(loads, track=None)
    decks = (loads, named, plays, empty)
    asks = [ask_similar(start.put(each)).effects != () for each in decks]
    assert asks == [False, True, True, True]
