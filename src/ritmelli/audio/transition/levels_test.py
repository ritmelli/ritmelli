import pytest

from ritmelli.audio.core.deck_test import block as samples
from ritmelli.audio.transition.levels import block_at, levels, second
from ritmelli.audio.transition.planner_test import HARD, kept
from ritmelli.audio.transition.render_test import LABELS

BENT = HARD._replace(bent=(6500, LABELS))


def test_a_bent_track_reads_its_labels_and_10_ms_a_block_before_and_past_them() -> None:
    end = LABELS[500] + 0.01
    found = [second(BENT, block) for block in (499, 500, 800, 1000, 1001)]
    assert found == pytest.approx([94.99, 95.0, LABELS[300], LABELS[500], end])
    near = [94.99, 94.996, LABELS[300] - 0.004, LABELS[300] + 0.004, end, end + 0.02]
    assert [block_at(BENT, at) for at in near] == [499, 500, 800, 800, 1001, 1003]


def test_the_last_90_s_keep_the_time_length_and_stereo_rms_of_each_block() -> None:
    last = samples(0.0)[:123]
    last[:, 1] = -0.5
    full = samples(0.25)
    track = kept(1.0, 100, [samples(1.0), *[full] * 8999, last])
    measured = levels(track)
    assert len(measured) == 9000
    assert measured[0] == (2.01, 480, 0.25)
    assert measured[-2] == (91.99, 480, 0.25)
    assert measured[-1] == pytest.approx((92.0, 123, 0.5 / 2**0.5))
    assert full[0, 0] == 0.25 and last[0, 1] == -0.5
