from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.retry import STREAM_RETRIES
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.health.ends import DeckEnd
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Check, Look, rules
from ritmelli.health.rules.ended_early import (
    ended_early,
    handed_over_early,
    stream_again,
)
from ritmelli.health.rules.stuck_loading_test import TRACK
from ritmelli.health.watch import Watch
from ritmelli.kernel import State

TWO = (Entry("q1", "mock:one", "busca secreta"), Entry("q2", "mock:two", "fulano"))
EARLY = stream_again, ended_early, handed_over_early


def told(
    recorded: Told, checks: tuple[Check, ...], /, *looks: Look
) -> list[tuple[str, dict[str, float]]]:
    recorded.clear()
    watch = Watch([each for each in rules if each.check in checks])
    for now in looks:
        watch.see(now)
    assert "ecret" not in str(recorded)
    return [(each["code"], each["numbers"]) for each in recorded]


def drops(
    recorded: Told, track: Track | None, /, *ends: tuple[QueueState, float]
) -> list[tuple[str, dict[str, float]]]:
    """One end in each look, a second apart, and a look with none after them."""
    deck = State().put(PlaybackState(track))
    kept = [DeckEnd(deck.put(queue), seconds) for queue, seconds in ends]
    looks = [look(at, State())._replace(end=e) for at, e in enumerate((*kept, None))]
    return told(recorded, EARLY, *looks)


def test_each_drop_of_a_stream_is_told_until_the_queue_gives_the_track_up(
    recorded: Told,
) -> None:
    most = int(STREAM_RETRIES)
    tries = [(QueueState(TWO, retries=n), 60.0) for n in (0, 0, most - 1, most)]
    kind = {"shelf": False, "youtube": True, "at_seconds": 60.0}
    rest = {**kind, "lost_most": True, "queued": 2}
    assert drops(recorded, TRACK, *tries) == [
        ("queue.stream_again", {**rest, "retries": 0}),
        ("queue.stream_again", {**rest, "retries": 0}),
        ("queue.stream_again", {**rest, "retries": most - 1}),
        ("queue.ended_early", {**rest, "retries": most}),
    ]


def test_a_file_that_ends_early_is_told_with_no_second_that_gives_its_length(
    recorded: Told,
) -> None:
    file = replace(TRACK, ref="shelf:dQw4w9WgXcQ")
    kind = {"shelf": True, "youtube": False}
    rest = {**kind, "retries": 0, "lost_most": False, "queued": 0}
    assert drops(recorded, file, (QueueState(), 79.0), (QueueState(), 150.0)) == [
        ("queue.ended_early", {**rest, "at_seconds": 79.0}),
        ("queue.ended_early", rest),
    ]


def test_an_end_near_the_length_or_with_no_length_or_no_track_is_not_told(
    recorded: Told,
) -> None:
    no_length = replace(TRACK, duration=None)
    for track, seconds in ((TRACK, 155.0), (no_length, 20.0), (None, 20.0)):
        assert drops(recorded, track, (QueueState(), seconds)) == []
