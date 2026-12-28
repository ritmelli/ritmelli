from ritmelli.features.queue.ops.near_end import STREAM_DROPPED, near_end


def test_the_cutoff_itself_counts_as_near_the_end() -> None:
    cutoff = 300.0 - STREAM_DROPPED
    assert not near_end(cutoff - 0.01, 300.0)
    assert near_end(cutoff, 300.0)
