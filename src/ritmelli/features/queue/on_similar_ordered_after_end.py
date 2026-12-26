from ritmelli.features.queue.ops.waits_for_similar import waits_for_similar
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import SimilarOrderedAfterEnd
from ritmelli.kernel import Outcome, Result, State, on


@on(SimilarOrderedAfterEnd)
def similar_ordered_after_end(
    state: State, _event: SimilarOrderedAfterEnd, /
) -> Outcome[Result]:
    if not waits_for_similar(state):
        return Outcome(state)
    return went_on(state) or Outcome(state)
