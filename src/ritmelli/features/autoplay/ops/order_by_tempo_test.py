from dataclasses import replace

from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State

DECK = Track("youtube:0000000deck", "Deck")
CLIMB = {
    "deck": Tempo(100.0, 100.0),
    "s1": Tempo(130.0, 130.0),
    "s2": Tempo(101.0, 101.0),
}


def similar(name: str, channel: str | None = None, /) -> Entry:
    return Entry(name, f"youtube:{name:0>11}", name, 200.0, channel, similar=True)


def queued(
    items: tuple[Entry, ...], tempos: dict[str, Tempo], deck: Track | None = DECK, /
) -> State:
    analyzed = tuple(
        VideoTempo(similar(name).ref, each) for name, each in tempos.items()
    )
    start = State().put(QueueState(items=items)).put(PlaybackState(deck))
    return start.put(AutoplayState(analyzed=analyzed))


def ordered(state: State, /) -> list[str]:
    return [each.qid for each in order_by_tempo(state).state[QueueState].items]


def test_the_case_of_v070_climbs_from_the_end_of_the_record_on_the_deck() -> None:
    names = ("90", "140", "none", "122", "61")
    end = Tempo(118.0, 120.0)
    tempos = {name: Tempo(float(name), float(name)) for name in names if name != "none"}
    deck = Track("shelf:r1", "Deck")
    start = queued(tuple(map(similar, names)), {**tempos, "deck": end}, deck)
    added = "2026-01-01T00:00:00+00:00"
    record = Record("r1", "Deck", 200.0, None, None, None, added, tempo=end)
    order = ["122", "61", "none", "140", "90"]
    assert ordered(start.put(LibraryState(shelf=(record,)))) == order
    saved = replace(record, youtube_id="0000000deck", tempo=None)
    assert ordered(start.put(LibraryState(shelf=(saved,)))) == order
    measured = queued(tuple(map(similar, names)), {**tempos, "deck": CLIMB["s1"]}, deck)
    both = replace(saved, tempo=end)
    assert ordered(measured.put(LibraryState(shelf=(both,)))) == order
    deleted = start.put(PlaybackState(replace(deck, tempo=end)))
    assert ordered(deleted) == order


def test_each_pick_moves_the_cursor_to_its_end_and_an_end_with_no_beat_leaps() -> None:
    tempos = {
        "deck": Tempo(80.0, 100.0),
        "c2": Tempo(151.0, 151.0),
        "n": Tempo(None, None),
        "b": Tempo(152.0, None),
        "c1": Tempo(153.0, 153.0),
        "a": Tempo(100.0, 150.0),
    }
    channels = {"c2": "Delta", "a": "Delta"}
    items = tuple(
        similar(name, channels.get(name)) for name in ("c2", "n", "u", "b", "c1", "a")
    )
    assert ordered(queued(items, tempos)) == ["a", "b", "n", "u", "c1"]


def test_the_unmeasured_one_takes_the_leap_and_one_a_little_below_serves() -> None:
    leap = {"deck": Tempo(120.0, None), "k": Tempo(120.0, 120.0)}
    assert ordered(queued((similar("k"), similar("u")), leap)) == ["u", "k"]
    below = {"deck": Tempo(120.0, 120.0), "l": Tempo(118.0, 118.0), "h": CLIMB["s1"]}
    items = (similar("u"), similar("l"), similar("h"))
    assert ordered(queued(items, below)) == ["l", "u", "h"]


def test_two_of_the_same_artist_never_in_a_row_while_another_is_left() -> None:
    tempos = {
        "deck": CLIMB["deck"],
        "a": CLIMB["s2"],
        "ab": Tempo(102.0, 102.0),
        "c": Tempo(104.0, 104.0),
    }
    channels = {"a": "Alpha", "ab": "Alpha, Beta", "c": "Gamma"}
    items = tuple(similar(name, channel) for name, channel in channels.items())
    video = replace(DECK, title="Alpha - Song (Official Video)", channel="alphaVEVO")
    assert ordered(queued(items, tempos, video)) == ["c", "ab", "a"]
    deck = replace(DECK, channel="Alpha")
    assert ordered(queued(items, tempos, deck)) == ["c", "ab", "a"]


def test_the_cursor_is_the_last_tempo_known_and_none_just_before_keeps_the_radio() -> (
    None
):
    items = (replace(similar("m"), similar=False), similar("s1"), similar("s2"))
    assert ordered(queued(items, CLIMB)) == ["m", "s1", "s2"]
    blank = {**CLIMB, "m": Tempo(None, None)}
    assert ordered(queued(items, blank)) == ["m", "s2", "s1"]


def test_only_the_first_held_by_the_transition_a_pinned_and_a_mine_stay() -> None:
    stays = Tempo(130.0, 100.0)
    tempos = {**CLIMB, "h": stays, "p": stays, "m": stays}
    tail = (similar("s1"), similar("s2"))
    armed = TransitionState(stage="armed", qid="h")
    assert ordered(queued((similar("h"), *tail), tempos).put(armed)) == [
        "h",
        "s2",
        "s1",
    ]
    pinned = replace(similar("p"), pinned=True)
    assert ordered(queued((pinned, *tail), tempos)) == ["p", "s2", "s1"]
    items = (similar("a", "Beta"), similar("g", "Beta"), similar("e", "Alpha"))
    start = queued(items, {**CLIMB, **dict.fromkeys(("a", "g", "e"), CLIMB["s2"])})
    queue = start[QueueState]
    held = TryingSimilar(
        Waiting(DECK, 32.0, entry=pinned),
        queue,
        frozenset(("a", "g")),
        frozenset(("a", "g")),
    )
    assert ordered(start.put(replace(queue, waiting=held))) == ["a", "g", "e"]
    mine = replace(similar("m"), similar=False)
    behind = queued((mine, similar("h"), similar("s2")), tempos).put(armed)
    assert ordered(behind) == ["m", "s2", "h"]
    start = queued((mine, *tail), tempos)
    built = replace(start[QueueState], shuffle=True, built_order=("m", "s1", "s2"))
    after = replace(built, items=(mine, *tail[::-1]), built_order=("m", "s2", "s1"))
    assert order_by_tempo(start.put(built)).state == start.put(after)
