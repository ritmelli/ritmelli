from dataclasses import replace
from queue import SimpleQueue

import ritmelli.features
from ritmelli.audio.effects import AdoptDeck, DeckEnded, DeckHandedOver, LoadDeck
from ritmelli.audio.mock import load_deck
from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over_test import HANDED, ONE, TWO
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.health import ends
from ritmelli.health.ends import DeckEnd, DeckHandover
from ritmelli.health.wrong_on_deck_test import PLAYING
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper

FEATURES = discover(ritmelli.features)
HEARD = ends.heard(FEATURES)
END = "queue", DeckEnded
HANDOVER = "transition", DeckHandedOver
LOAD = LoadDeck("memory:mock:one", 0.0, False, None)


def ended(state: State, seconds: float, /) -> None:
    HEARD.reactions[END](state, DeckEnded(LOAD, 0, seconds))


def left() -> list[DeckEnd | DeckHandover]:
    return [*iter(ends.taken, None)]


def test_an_end_counts_only_when_its_track_is_still_the_one_on_the_deck() -> None:
    sent: SimpleQueue[LoadDeck | AdoptDeck] = SimpleQueue()

    def load(effect: LoadDeck, emit: Emit, /) -> None:
        sent.put(effect)
        load_deck(effect, emit)

    def adopt(effect: AdoptDeck, emit: Emit, /) -> None:
        emit(DeckEnded(effect, 0, 30.0))
        sent.put(effect)

    made = executors("mock", EFFECT_PACKAGES)
    for effect, run in ((LoadDeck, load), (AdoptDeck, adopt)):
        made[effect] = made[effect]._replace(run=run)
    items = tuple(Entry(n, f"mock:{n}", n, 180.0) for n in ("one", "two", "handover"))
    keeper = Keeper(HEARD, made, State().put(QueueState(items)))
    left()
    keeper.start()
    for _ in range(2):
        keeper.submit("skip", {}, Role.PC, "").result(1)
    skipped, handed_over, _ = (sent.get(timeout=1) for _ in range(3))
    for late in (skipped, handed_over):
        keeper.post(DeckEnded(late, 0, 20.0))
    keeper.stop()
    assert [end.seconds for end in left()] == [30.0]
    assert keeper.snapshot().state[PlaybackState].status == "ended"
    assert HEARD.reactions[END].__module__ == FEATURES.reactions[END].__module__


def test_with_nobody_to_take_them_only_the_newest_few_ends_stay() -> None:
    for second in range(50):
        ended(PLAYING, float(second))
    seconds = [end.seconds for end in left()]
    assert seconds == [float(second) for second in range(50 - len(seconds), 50)]
    assert 1 < len(seconds) < 50


def test_a_track_that_ends_before_the_app_finds_the_next_one_leaves_a_reason(
    recorded: Told,
) -> None:
    finding = TransitionState(stage="finding")
    due, planning = TransitionState(stage="due"), TransitionState(stage="planning")
    left()
    ended(PLAYING.put(finding), 100.0)
    ended(PLAYING.put(due), 157.0)
    ended(PLAYING.put(planning), 157.0)
    ended(State().put(finding), 157.0)
    assert (len(left()), recorded) == (4, [])
    ended(PLAYING.put(finding), 157.0)
    assert len(left()) == 1
    [told] = recorded
    assert (told["kind"], told["code"]) == ("reason", "transition.next_too_late")
    assert told["numbers"] == {}


def test_a_handover_counts_only_when_the_deck_takes_it_and_never_as_a_late_next_track(
    recorded: Told,
) -> None:
    silent = TransitionState(stage="finding", armed=Armed(TWO, PLAN))
    says = replace(silent, armed=Armed(TWO, replace(PLAN, file_end=239.9)))
    playing = State().put(PlaybackState(ONE, "playing")).put(says)
    loading = playing.put(PlaybackState(ONE, "loading", starting=True))
    heard, asked = HEARD.reactions[HANDOVER], FEATURES.reactions[HANDOVER]
    left()
    for state in (loading, playing.put(silent), playing):
        assert heard(state, HANDED) == asked(state, HANDED)
    [kept] = left()
    assert kept == DeckHandover(playing, HANDED.out_seconds, 239.9)
    assert (heard.__module__, recorded) == (asked.__module__, [])
