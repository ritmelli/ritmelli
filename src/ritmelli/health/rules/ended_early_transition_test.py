from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState
from ritmelli.health.ends import HandedOver
from ritmelli.health.episode_test import look
from ritmelli.health.rules.ended_early_test import EARLY, TWO, told
from ritmelli.health.rules.stuck_loading_test import TRACK
from ritmelli.kernel import State


def leaves(
    recorded: Told, track: Track, read: float, out_seconds: float, /
) -> list[tuple[str, dict[str, float]]]:
    """The track goes out in a handover, after a new stream and with two waiting."""
    state = State().put(PlaybackState(track)).put(QueueState(TWO, retries=1))
    handed = HandedOver(state, out_seconds, read)
    return told(recorded, EARLY, look(0.0, State())._replace(end=handed))


def test_a_track_cut_where_the_next_one_takes_over_is_told_with_the_second_it_left(
    recorded: Told,
) -> None:
    rest = {"shelf": False, "youtube": True, "retries": 1, "queued": 2}
    assert leaves(recorded, TRACK, 79.2, 78.9) == [
        ("transition.ended_early", {**rest, "lost_most": True, "at_seconds": 78.9})
    ]
    assert leaves(recorded, TRACK, 150.0, 149.7) == [
        ("transition.ended_early", {**rest, "lost_most": False})
    ]


def test_a_track_read_to_its_end_is_not_told_however_long_before_it_the_next_one_comes(
    recorded: Told,
) -> None:
    hard, faded, silent = 157.6, 149.4, 136.9
    for out_seconds in (hard, faded, silent):
        assert leaves(recorded, TRACK, 157.99, out_seconds) == []


def test_a_handover_of_a_track_with_no_length_is_not_told(recorded: Told) -> None:
    assert leaves(recorded, replace(TRACK, duration=None), 79.2, 78.9) == []
