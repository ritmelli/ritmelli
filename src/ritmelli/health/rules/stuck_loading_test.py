from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.health.episode import Episode
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Wrong, rules
from ritmelli.health.rules.stuck_loading import STUCK_LOADING_S, stuck_loading
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources.run import RESOLVE_TIMEOUT
from ritmelli.sources.standby import BACKUP_WAIT

TRACK = Track("youtube:dQw4w9WgXcQ", "Nome Secreto", 158.0, "fulano", similar=True)
OTHER = replace(TRACK, ref="youtube:aaaaaaaaaaa")
SAVE = Download(
    TRACK.ref, "download", "busca secreta", "running", 0.1, None, None, True, 0.0
)


def loading(track: Track, *downloads: Download, sent: bool = False) -> State:
    deck = PlaybackState(track=track, status="loading", load_sent=sent)
    return State().put(deck).put(LibraryState(downloads=downloads))


def watch(*looks: tuple[float, State]) -> None:
    [found] = [each for each in rules if each.check is stuck_loading]
    episode = Episode(found)
    for now in [look(at, state) for at, state in looks]:
        episode.see(now, now)


def test_a_track_that_never_leaves_loading_is_told_once_until_it_plays(
    recorded: Told,
) -> None:
    stuck, ended = loading(TRACK, sent=True), STUCK_LOADING_S + 3
    watch((0.0, stuck), (STUCK_LOADING_S - 1, stuck))
    for status in ("paused", "ended"):
        left = State().put(PlaybackState(track=TRACK, status=status))
        watch((0.0, left), (STUCK_LOADING_S, left))
    assert recorded == []
    playing = State().put(PlaybackState(track=TRACK, status="playing"))
    watch((0.0, stuck), (STUCK_LOADING_S, stuck), (ended - 1, stuck), (ended, playing))
    track = {"shelf": False, "youtube": True, "recommended": True}
    waits = {"sent_to_sound": True, "saving": False, "saved": 0.0}
    code = "playback.stuck_loading"
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        (code, {"over": False, **track, **waits}),
        (code, {"over": True, "lasted_seconds": ended}),
    ]


def test_only_a_load_past_the_slowest_that_still_plays_is_stuck(recorded: Told) -> None:
    ahead = address = RESOLVE_TIMEOUT
    slow = ahead + address + FREEZE_S + BACKUP_WAIT + FREEZE_S
    watch((0.0, loading(TRACK)), (slow, loading(TRACK)))
    assert recorded == []
    watch((0.0, loading(TRACK)), (slow + 5, loading(TRACK)))
    assert len(recorded) == 1


def test_another_track_and_a_save_that_moves_start_the_wait_over(
    recorded: Told,
) -> None:
    other, told_at = loading(OTHER), 30 + STUCK_LOADING_S
    watch((0.0, loading(TRACK)), (30.0, other), (told_at - 1, other))
    moved = loading(TRACK, replace(SAVE, progress=0.4567))
    watch((0.0, loading(TRACK, SAVE)), (30.0, moved), (told_at - 1, moved))
    assert recorded == []
    watch((0.0, loading(TRACK, SAVE)), (30.0, moved), (told_at, moved))
    [told] = recorded
    assert (told["numbers"]["saving"], told["numbers"]["saved"]) == (True, 0.46)


def test_it_says_the_kind_of_the_track_and_only_a_save_it_waits_for() -> None:
    link = replace(TRACK, ref="youtube:https://example.com/Nome Secreto")
    shelf = Track("shelf:dQw4w9WgXcQ", "Nome Secreto")
    not_its_own = (replace(SAVE, id=OTHER.ref), replace(SAVE, status="error"))
    said = {"youtube": 0, "shelf": 0, "recommended": 0}
    waits = {"sent_to_sound": 0, "saving": 0, "saved": 0}
    for track, kind in (
        (TRACK, {"youtube": 1, "recommended": 1}),
        (link, {"recommended": 1}),
        (shelf, {"shelf": 1}),
    ):
        now = look(0.0, loading(track, *not_its_own))
        assert stuck_loading(now, now) == Wrong((track.ref, None), said | kind | waits)
