from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, entry, similar
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import SimilarFound


def test_a_similar_entry_that_fills_an_empty_queue_is_the_new_first() -> None:
    start = State().put(QueueState(next_qid=5)).put(AutoplayState())
    found = SimilarFound(ASKED, (similar("fits0000001"),))
    filled = QueueState(items=(entry("q5", "fits0000001"),), next_qid=6)
    assert similar_found(start, found) == Outcome(
        start.put(filled).put(AutoplayState(found=found.tracks, found_of=ASKED.ref)),
        events=(NextChanged(),),
    )
