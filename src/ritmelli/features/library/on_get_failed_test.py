from ritmelli.features.library.on_get_failed import get_failed
from ritmelli.features.library.on_got import Checked
from ritmelli.features.library.ops.youtube_check import PROBE
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.http.effects import Get, GetFailed


def test_a_get_of_youtube_that_failed_sets_it_down_and_replies_down() -> None:
    failed = GetFailed(Get(PROBE), "no answer in 3 s")
    assert get_failed(State().put(LibraryState()), failed) == Outcome(
        State().put(LibraryState(youtube_down=True)), result=Checked(down=True)
    )
