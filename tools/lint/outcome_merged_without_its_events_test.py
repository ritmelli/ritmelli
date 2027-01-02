import ast
from pathlib import Path
from unittest import mock

import outcome_merged_without_its_events as rule
import pytest

OPS = {
    "src/ritmelli/features/autoplay/ops/ask_tempo.py": """\
def ask_tempo(state: State, /) -> Outcome[Result]:
    record = played(state, ref)
    if record is not None:
        return Outcome(idle, effects=again, events=(AnalysisAsked(record),))
    return Outcome(asked, effects=(Resolve(ref, lane="autoplay.tempo"),))
""",
    "src/ritmelli/features/autoplay/ops/look_again.py": """\
from ritmelli.features.autoplay.ops.ask_tempo import ask_tempo


def look_again(state: State, /) -> Outcome[Result]:
    if state[AutoplayState].analyzing is not None:
        return Outcome(state)
    return ask_tempo(state)
""",
    "src/ritmelli/features/playback/ops/resumed.py": """\
def resumed(state: State, /) -> Outcome[Result]:
    if deck.status == "idle":
        return Outcome(state, events=(DeckAsked(track, 0.0, False),))
    return Outcome(playing, effects=(ResumeDeck(),))
""",
}
LOOK = "from ritmelli.features.autoplay.ops.look_again import look_again\n"
RESUME = "from ritmelli.features.playback.ops.resumed import resumed\n"
DROPPED = f"""\
{RESUME}
def answered(state: State, event: TracksFound | SongsFound, /) -> Outcome[Requested]:
    going = resumed(state)
    said = Requested("already_playing", track.title, None)
    return Outcome(going.state, effects=going.effects, result=said)
"""
OCCURRENCES = {
    "#1361": {
        "src/ritmelli/features/autoplay/on_similar_found.py": f"""\
{LOOK}
def similar_found(state: State, event: SimilarFound, /) -> Outcome[Result]:
    looked: Outcome[Result] = (
        Outcome(ordered.state) if waits else look_again(ordered.state)
    )
    effects = (*ordered.effects, *looked.effects)
    return replace(ordered, state=looked.state, effects=effects)
""",
        "src/ritmelli/features/autoplay/on_album_track_found.py": f"""\
{LOOK}
def swap_for_album_track(state: State, event: AlbumTrackFound, /) -> Outcome[Result]:
    looked = look_again(after)
    return Outcome(looked.state, effects=(saved, *looked.effects), events=again)
""",
        "src/ritmelli/features/autoplay/on_album_track_failed.py": f"""\
{LOOK}
def album_lookup_failed(state: State, event: AlbumTrackFailed, /) -> Outcome[Result]:
    looked = look_again(state.put(replace(autoplay, failed_lookups=failed)))
    return Outcome(looked.state, effects=(Wait(FAILED_AGAIN_AFTER), *looked.effects))
""",
        "src/ritmelli/features/autoplay/autoplay.py": f"""\
{LOOK}
class Autoplay(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        looked = look_again(left)
        effects = (saved, *ask_similar(left), *looked.effects)
        return Outcome(looked.state, effects=effects, events=changed)
""",
    },
    "#2586": {"src/ritmelli/features/request/on_tracks_found.py": DROPPED},
}
FLAGGED = {
    "#1361": ([4, 4, 4, 5], "looked", "look_again"),
    "#2586": ([4], "going", "resumed"),
}
OTHER_FORMS = f"""\
from ritmelli.features.queue.ops.went_on import went_on as goes_on
{RESUME}
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    on = goes_on(state)
    if on is None:
        return Outcome(state)
    return Outcome(on.state, effects=on.effects)


def deck_resumed(state: State, event: DeckResumed, /) -> Outcome[Result]:
    if (later := _later(state)).state != state:
        return Outcome(later.state)
    return Outcome(state)


def _later(state: State, /) -> Outcome[Result]:
    return replace(stream_failed(state), events=(DeckAsked(track, 0.0, False),))
"""
WENT_ON = """\
RETRY = 2.0


def went_on(state: State, /) -> Outcome[Result] | None:
    return Outcome(loaded, (resolve,), (DeckChanged(moved=True),))
"""
GIVEN_UP = f"""\
{LOOK}from ritmelli.kernel import Outcome, Result, State


def given_up(state: State, stage: str, /) -> Outcome[Result]:
    waits = look_again(state).effects
    return Outcome(left, waits) if waits else given_up(left, stage)
"""
GOOD_FORMS = f"""\
from ritmelli.features.transition.ops.given_up import given_up
{LOOK}{RESUME}
def merged(state: State, /) -> Outcome[Requested]:
    going = resumed(state)
    return Outcome(going.state, going.effects, going.events, result=said)


def returned_whole(state: State, /) -> Outcome[Result]:
    looked = look_again(state)
    return replace(looked, state=looked.state.put(kept))


def with_no_events_to_give(state: State, /) -> Outcome[Result]:
    left = given_up(state, "planning")
    return Outcome(left.state, effects=left.effects)


def without_its_state(state: State, /) -> Outcome[Result]:
    left = look_again(state)
    return Outcome(state, effects=left.effects)
"""


def flagged(root: Path, files: dict[str, str]) -> list[tuple[int, str]]:
    for where, text in {**OPS, **files}.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
    with mock.patch.object(rule, "ROOT", root):
        return [
            hit
            for where, text in files.items()
            for hit in rule.check(Path(where), ast.parse(text), text)
        ]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    lines, name, giver = FLAGGED[pr]
    message = (
        f"{name}.state goes on without {name}.events, and {giver} can give some."
        " Merge them too."
    )
    hits = flagged(tmp_path, OCCURRENCES[pr])
    assert hits == [(line, message) for line in lines]


def test_an_alias_a_walrus_a_compared_name_and_events_by_position_are_read(
    tmp_path: Path,
) -> None:
    files = {
        "src/ritmelli/features/queue/on_deck_failed.py": OTHER_FORMS,
        "src/ritmelli/features/queue/ops/went_on.py": WENT_ON,
    }
    assert flagged(tmp_path, files) == [
        (5, rule.MESSAGE.format("on", "goes_on")),
        (12, rule.MESSAGE.format("later", "_later")),
    ]


def test_events_merged_or_passed_whole_none_to_give_a_test_and_other_folders_pass(
    tmp_path: Path,
) -> None:
    files = {
        "src/ritmelli/features/queue/on_waited.py": GOOD_FORMS,
        "src/ritmelli/features/transition/ops/given_up.py": GIVEN_UP,
        "src/ritmelli/features/request/on_tracks_found_test.py": DROPPED,
        "src/ritmelli/testing.py": DROPPED,
    }
    assert flagged(tmp_path, files) == []
