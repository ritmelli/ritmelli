import pytest

from ritmelli.features.library.on_got import Checked, got
from ritmelli.features.library.ops.youtube_check import PROBE
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.http.effects import Get, Got


@pytest.mark.parametrize("down", [True, False])
def test_any_answer_of_youtube_even_an_error_page_clears_it_and_replies_up(
    down: bool,
) -> None:
    start = State().put(LibraryState(youtube_down=down))
    answered = Got(Get(PROBE), 403)
    assert got(start, answered) == Outcome(
        State().put(LibraryState()), result=Checked(down=False)
    )
