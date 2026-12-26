from dataclasses import replace

import pytest

from ritmelli.audio.a_to_b_test import Told, next_track, rigged
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.transition.planner import VOLUME, Planned

WHOLE = Growing("a.webm")
WHOLE.notify(True)


@pytest.mark.parametrize(
    ("on_air", "before", "dropped"),
    [
        ("https://a", 64.01, True),
        (Growing("a.webm"), 64.01, True),
        (WHOLE, 64.01, False),
        ("a.webm", 64.01, False),
        ("https://a", 64.0, False),
        ("https://a", None, False),
    ],
)
def test_a_track_read_to_64_s_gets_a_transition_unless_its_stream_dropped_there(
    text: str, on_air: str, before: float | None, dropped: bool
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 400), None)
    tapes = opener(a, Tape(music(*[0.25] * 100), None))
    with rigged(text, told, tapes, on_air=on_air) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, before)
        assert told.wait(Plan if dropped else Planned)
    assert told.of(Plan) == [replace(VOLUME, reason="no_end")] * dropped
