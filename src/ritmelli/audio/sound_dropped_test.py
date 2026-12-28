from dataclasses import replace

import pytest

from ritmelli.audio.a_to_b_test import Told, next_track, rigged
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, Continue
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound_transition_test import StalledFrom
from ritmelli.audio.transition.planner import VOLUME, Planned

WHOLE = Growing("a.webm")
WHOLE.notify(True)


@pytest.mark.parametrize(
    ("on_air", "tail", "before", "dropped"),
    [
        ("https://a", 168, 64.0, True),
        (Growing("a.webm"), BLOCK, 64.01, True),
        (WHOLE, BLOCK, 64.01, False),
        ("a.webm", BLOCK, 64.01, False),
        ("https://a", BLOCK, 64.0, False),
        ("https://a", 168, None, False),
    ],
)
def test_only_a_stream_ending_before_the_cutoff_loses_its_transition(
    text: str, on_air: str, tail: int, before: float | None, dropped: bool
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 400)[: 399 * BLOCK + tail], None)
    tapes = opener(a, Tape(music(*[0.25] * 100), None))
    with rigged(text, told, tapes, on_air=on_air) as (sound, _):
        if tail < BLOCK:
            assert a.closed.wait(1)
        stalled = StalledFrom(sound, 61.0)
        sound.use(stalled, 0)
        sound.send(Continue(6, 0))
        assert stalled.there.wait(1)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, before)
        assert told.wait(Plan if dropped else Planned)
        stalled.go.set()
    assert told.of(Plan) == [replace(VOLUME, reason="no_end")] * dropped
