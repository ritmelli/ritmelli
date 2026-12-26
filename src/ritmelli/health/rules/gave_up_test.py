from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.health.episode_test import look
from ritmelli.health.rules.ended_early_test import TWO, told
from ritmelli.health.rules.gave_up import gave_up, queue_stopped
from ritmelli.kernel import Message, State
from ritmelli.sources.standby_told_test import BOT

NO_INTERNET = "<urlopen error [Errno 11001] getaddrinfo failed>"
TIMED_OUT = Track("youtube:dQw4w9WgXcQ", "Nome Secreto timed out")
ALONE = State().put(PlaybackState(TIMED_OUT, "loading"))
QUEUED = ALONE.put(QueueState(TWO))


def failures(recorded: Told, /, *states: State) -> list[tuple[str, dict[str, float]]]:
    """One look a second, from a deck that loads."""
    looks = [look(at, state) for at, state in enumerate((ALONE, *states))]
    return told(recorded, (gave_up, queue_stopped), *looks)


def failed(state: State, detail: str, /) -> State:
    return play_failed(state, "queue.play_failed", detail=detail).state


def test_a_track_that_fails_says_if_the_queue_stopped_and_if_the_internet_was_out(
    recorded: Told,
) -> None:
    missing = play_failed(ALONE, "queue.audio_missing").state
    for state, code, queued, offline in (
        (failed(ALONE, BOT), "playback.gave_up", 0, False),
        (failed(ALONE, NO_INTERNET), "playback.gave_up", 0, True),
        (missing, "playback.gave_up", 0, False),
        (failed(QUEUED, NO_INTERNET), "queue.stopped", 2, True),
    ):
        numbers = {"queued": queued, "offline": offline}
        assert failures(recorded, state) == [(code, numbers)]


def test_one_failure_is_told_once_as_the_queue_fills_and_the_same_again_is_another(
    recorded: Told,
) -> None:
    first, second = failed(ALONE, BOT), failed(ALONE, BOT)
    filled = second.put(QueueState(TWO))
    once = ("playback.gave_up", {"queued": 0, "offline": False})
    assert failures(recorded, first, second, filled, second) == [once, once]


def test_an_error_of_a_device_or_of_the_track_before_and_a_stop_are_not_told(
    recorded: Told,
) -> None:
    unplugged = Message("devices.missing_mic", {"name": "Microfone Secreto (USB)"}, "")
    stopped = QUEUED.put(PlaybackState())
    of_a_device = errored(stopped, unplugged)
    next_loads = errored(QUEUED, failed(QUEUED, BOT)[PlaybackState].error)
    assert failures(recorded, of_a_device, next_loads, stopped) == []
