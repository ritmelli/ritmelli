from ritmelli.features.library.delete_test import undo
from ritmelli.features.library.on_waited import waited
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.storage.effects import EndUndo


def test_the_wait_of_a_deleted_record_ends_its_undo_and_one_with_no_lane_does_not() -> (
    None
):
    for wait, effects in ((undo("r1"), (EndUndo("r1"),)), (Wait(60.0), ())):
        ended = Waited(wait, "2026-01-01T00:00:00+00:00")
        assert waited(State(), ended) == Outcome(State(), effects=effects)
