from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.library.on_audio_missing_test import ONE
from ritmelli.features.library.state import LibraryState
from ritmelli.health.report_test import SILENCE, lines
from ritmelli.health.rules.stuck_loading_test import TRACK
from ritmelli.health.wrong_on_deck_test import DECK
from ritmelli.kernel import State


def test_a_song_saved_from_a_link_opens_at_its_third_silence(recorded: Told) -> None:
    linked = replace(ONE, id="two~73abe917", link="https://example.com/two")
    shelf = State().put(LibraryState(shelf=(ONE, linked)))
    from_file, from_link = (
        shelf.put(replace(DECK, track=replace(TRACK, ref=f"shelf:{each.id}")))
        for each in (ONE, linked)
    )
    songs = (from_link, from_file, from_link, from_link)
    seen = [(state, second) for state in songs for second in SILENCE]
    told = lines(recorded, 3, *seen)
    assert told == [False, False, True, False, False, False, True, False]
