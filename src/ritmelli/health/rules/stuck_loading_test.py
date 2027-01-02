from dataclasses import replace

from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.health.episode import Episode
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Wrong, rules
from ritmelli.health.rules.stuck_loading import stuck_loading
from ritmelli.kernel import State
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.sources.run import RESOLVE_TIMEOUT
from ritmelli.sources.standby import REQUESTED

TRACK = Track("youtube:dQw4w9WgXcQ", "Nome Secreto", 158.0, "fulano", similar=True)
OTHER = replace(TRACK, ref="youtube:aaaaaaaaaaa")
SAVE = Download(
    TRACK.ref, "download", "busca secreta", "running", 0.1, None, None, True, 0.0
)


def loading(track: Track, *downloads: Download, sent: bool = False) -> State:
    deck = PlaybackState(track, "loading", starting=True, load_sent=sent)
    return State().put(deck).put(LibraryState(downloads=downloads))


def watch(*looks: tuple[float, State]) -> None:
    [found] = [each for each in rules if each.check is stuck_loading]
    episode = Episode(found._replace(opens=1), [])
    for now in [look(at, state) for at, state in looks]:
        episode.see(now, now)


def test_a_track_that_never_leaves_loading_is_told_once_until_it_plays(
    recorded: Told,
) -> None:
    stuck = loading(TRACK, sent=True)
    watch((0.0, stuck), (74.0, stuck))
    held = State().put(PlaybackState(TRACK, "paused", starting=True))
    watch((0.0, held), (75.0, held))
    assert recorded == []
    playing = State().put(PlaybackState(track=TRACK, status="playing"))
    watch((0.0, stuck), (75.0, stuck), (77.0, stuck), (78.0, playing))
    track = {"shelf": False, "youtube": True, "recommended": True}
    waits = {"sent_to_sound": True, "saving": False, "saved": 0.0}
    code = "playback.stuck_loading"
    assert [(each["code"], each["numbers"]) for each in recorded] == [
        (code, {"over": False, **track, **waits}),
        (code, {"over": True, "lasted_seconds": 78.0}),
    ]
    assert [each["opens"] for each in recorded] == [True, False]


def test_a_slow_load_that_still_plays_is_not_stuck(recorded: Told) -> None:
    ahead = address = RESOLVE_TIMEOUT
    download = FREEZE_S + REQUESTED + FREEZE_S + REQUESTED
    slow = ahead + address + download
    asked = loading(replace(TRACK, similar=False))
    watch((0.0, asked), (slow, asked))
    assert recorded == []


def test_another_track_and_a_save_that_moves_start_the_wait_over(
    recorded: Told,
) -> None:
    other = loading(OTHER)
    watch((0.0, loading(TRACK)), (30.0, other), (104.0, other))
    moved = loading(TRACK, replace(SAVE, progress=0.4567))
    watch((0.0, loading(TRACK, SAVE)), (30.0, moved), (104.0, moved))
    assert recorded == []
    watch((0.0, loading(TRACK, SAVE)), (30.0, moved), (105.0, moved), (110.0, other))
    told, over = recorded
    assert (told["numbers"]["saving"], told["numbers"]["saved"]) == (True, 0.46)
    assert (told["opens"], over["opens"]) == (False, False)


def test_it_says_the_kind_of_the_track_and_a_save_it_waits_for_does_not_count() -> None:
    link = replace(TRACK, ref="youtube:https://example.com/Nome Secreto")
    shelf = Track("shelf:dQw4w9WgXcQ", "Nome Secreto")
    not_its_own = (replace(SAVE, id=OTHER.ref), replace(SAVE, status="error"))
    said = {"youtube": 0, "shelf": 0, "recommended": 0}
    waits = {"sent_to_sound": 0, "saving": 0, "saved": 0}
    for at in (0.0, 0.1):
        saves = {"youtube": 1, "recommended": 1, "saving": 1, "saved": at}
        now = look(0.0, loading(TRACK, replace(SAVE, progress=at)))
        its_own = Wrong((TRACK.ref, at), said | waits | saves, counts=False)
        assert stuck_loading(now, now) == its_own
    for track, kind in (
        (TRACK, {"youtube": 1, "recommended": 1}),
        (link, {"recommended": 1}),
        (shelf, {"shelf": 1}),
    ):
        now = look(0.0, loading(track, *not_its_own))
        assert stuck_loading(now, now) == Wrong((track.ref, None), said | kind | waits)
