import numpy as np

from ritmelli.audio.core.voice import To48k


def test_a_voice_that_wraps_the_ring_in_two_views_comes_out_as_one_piece() -> None:
    voice = np.arange(10, dtype=np.float32)
    whole = To48k(32)((voice,), 36000)
    split = To48k(32)((voice[:5], voice[5:]), 36000)
    assert split.tolist() == whole.tolist()


def test_the_line_between_samples_goes_on_from_one_piece_to_the_next() -> None:
    to48k = To48k(32)
    first = to48k((np.array([0, 4, 8, 12], np.float32),), 36000).tolist()
    assert first == [0, 0, 2, 5, 8, 11]
    assert to48k((np.array([16, 20], np.float32),), 36000).tolist() == [14, 17]


def test_more_voice_than_the_buffers_keeps_the_newest() -> None:
    views = (np.array([1, 2, 3], np.float32), np.array([4, 5, 6, 7, 8], np.float32))
    assert To48k(4)(views, 48000).tolist() == [4, 5, 6, 7]


def test_a_piece_after_a_wrap_starts_from_the_last_sample_before_it() -> None:
    to48k = To48k(400)
    quiet = np.full(147, 0.25, np.float32)
    to48k((quiet[:1], quiet[1:]), 44100)
    assert to48k((np.full(147, 0.75, np.float32),), 44100)[0] == 0.25
