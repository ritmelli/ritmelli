from dataclasses import replace

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_handed_over_test import SIMILAR, TWO
from ritmelli.features.transition.on_deck_marked_test import WAITING
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import NextChanged
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING
from ritmelli.kernel import Outcome


def test_a_change_in_the_wait_before_the_mark_only_starts_the_wait_again() -> None:
    for burst in ("asked", "changed"):
        for items in ((SIMILAR, TWO), (TWO, SIMILAR), ()):
            waiting = PLAYING.put(QueueState(items=items))
            state = waiting.put(replace(WAITING, burst=burst))
            changed = waiting.put(replace(WAITING, burst="changed"))
            assert next_changed(state, NextChanged()) == Outcome(
                changed, effects=(quiet(),)
            )


def test_a_wait_keeps_the_early_download_that_already_went_out() -> None:
    for burst in ("asked", "changed"):
        assert upcoming(PLAYING.put(replace(WAITING, burst=burst))) == (EARLY,)
