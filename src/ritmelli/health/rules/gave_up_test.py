from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.health.episode_test import look
from ritmelli.health.rules.ended_early_test import TWO, told
from ritmelli.health.rules.gave_up import gave_up, queue_stopped
from ritmelli.kernel import Message, State
from ritmelli.sources.standby_told_test import BOT, OFFLINE

TIMED_OUT = Track("youtube:dQw4w9WgXcQ", "Nome Secreto timed out")
ALONE = State().put(PlaybackState(TIMED_OUT, "loading"))
QUEUED = ALONE.put(QueueState(TWO))


def failures(recorded: Told, /, *states: State) -> list[tuple[str, dict[str, float]]]:
    looks = [look(at, state) for at, state in enumerate(states)]
    return told(recorded, (gave_up, queue_stopped), *looks)


def failed(state: State, detail: str, /) -> State:
    return play_failed(state, "queue.play_failed", detail=detail).state


def test_a_failure_says_if_the_queue_stopped_and_if_offline_also_before_any_look(
    recorded: Told,
) -> None:
    for state, code, queued, offline in (
        (failed(ALONE, BOT), "playback.gave_up", 0, False),
        (failed(ALONE, OFFLINE[0]), "playback.gave_up", 0, True),
        (play_failed(ALONE, "queue.audio_missing").state, "playback.gave_up", 0, False),
        (failed(QUEUED, OFFLINE[0]), "queue.stopped", 2, True),
    ):
        numbers = {"queued": queued, "offline": offline}
        assert failures(recorded, state, state, ALONE, state) == [(code, numbers)] * 2


def test_one_failure_is_told_once_as_the_queue_fills_and_the_same_again_is_another(
    recorded: Told,
) -> None:
    first, second = failed(ALONE, BOT), failed(ALONE, BOT)
    filled = QUEUED.put(PlaybackState(error=second[PlaybackState].error, repeat=True))
    once = ("playback.gave_up", {"queued": 0, "offline": False})
    assert failures(recorded, first, second, filled, second) == [once, once]


def test_an_error_of_a_device_or_with_a_track_on_the_deck_and_a_stop_are_not_told(
    recorded: Told,
) -> None:
    name = {"name": "Microfone Secreto (USB)"}
    gone = QUEUED.put(PlaybackState(error=Message("devices.missing_mic", name, "")))
    silent = QUEUED.put(PlaybackState(error=Message("devices.silent", name, "")))
    assert failures(recorded, gone, silent) == []
    error = failed(QUEUED, BOT)[PlaybackState].error
    for status in ("loading", "playing", "paused", "ended"):
        stays = QUEUED.put(PlaybackState(TIMED_OUT, status, error))
        assert failures(recorded, stays, silent, stays, State()) == []
