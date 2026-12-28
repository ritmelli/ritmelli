from dataclasses import replace

import pytest

from ritmelli.audio.a_to_b_test import Told, manual_playback, next_track, rigged
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, Continue, Started
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.transition.planner import VOLUME, Planned

WHOLE = Growing("a.webm")
WHOLE.notify(True)


@pytest.mark.parametrize(
    ("on_air", "tail", "before", "dropped"),
    [
        ("https://a", 168, 62.0, True),
        (Growing("a.webm"), BLOCK, 62.01, True),
        (WHOLE, BLOCK, 62.01, False),
        ("a.webm", BLOCK, 62.01, False),
        ("https://a", BLOCK, 62.0, False),
        ("https://a", 168, None, False),
    ],
)
def test_only_a_stream_ending_before_the_cutoff_loses_its_transition(
    text: str, on_air: str, tail: int, before: float | None, dropped: bool
) -> None:
    check_transition(text, on_air, 199 * BLOCK + tail, before, dropped, 100)


def check_transition(
    text: str, on_air: str, frames: int, before: float | None, dropped: bool, play: int
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 200)[:frames], None)
    tapes = opener(a, Tape(music(*[0.25] * 100), None))
    with pytest.MonkeyPatch.context() as patch:
        advance = manual_playback(patch)
        with rigged(text, told, tapes, advance=advance, on_air=on_air) as (sound, _):
            assert a.closed.wait(1)
            sound.send(Continue(6, 0))
            advance(play)
            assert told.wait(Started)[0].seconds == 60.0
            cutoff = () if before is None else (before,)
            sound.prepare(next_track(2, "b.webm"), (None, None), told, *cutoff)
            assert told.wait(Plan if dropped else Planned)
    assert told.of(Plan) == [replace(VOLUME, reason="no_end")] * dropped
