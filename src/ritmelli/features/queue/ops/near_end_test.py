from ritmelli.features.queue.ops.near_end import near_end


def test_the_last_five_seconds_include_the_instant_they_begin() -> None:
    assert not near_end(294.99, 300.0)
    assert near_end(295.0, 300.0)
