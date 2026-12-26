from queue import SimpleQueue

import ritmelli.features
from ritmelli.audio.effects import AdoptDeck, DeckEnded, LoadDeck
from ritmelli.audio.mock import load_deck
from ritmelli.diagnostics.calls_test import Told
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.health import ends
from ritmelli.health.ends import DeckEnd
from ritmelli.health.wrong_on_deck_test import PLAYING
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper

FEATURES = discover(ritmelli.features)
HEARD = ends.heard(FEATURES)
END = "queue", DeckEnded
LOAD = LoadDeck("memory:mock:one", 0.0, False, None)


def ended(state: State, seconds: float, /) -> None:
    HEARD.reactions[END](state, DeckEnded(LOAD, 0, seconds))


def left() -> list[DeckEnd]:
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
    lengths = {"one": None, "two": 180.0, "handover": 180.0}
    items = tuple(Entry(n, f"mock:{n}", n, length) for n, length in lengths.items())
    start = State().put(QueueState(items)).put(AutoplayState(on=False))
    keeper = Keeper(HEARD, made, start)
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
    assert 1 < len(seconds) < 9


def test_a_track_that_ends_before_the_app_finds_the_next_one_leaves_a_reason(
    recorded: Told,
) -> None:
    finding = TransitionState(stage="finding")
    planning = TransitionState(stage="planning")
    left()
    ended(PLAYING.put(finding), 100.0)
    ended(PLAYING.put(planning), 157.0)
    ended(State().put(finding), 157.0)
    assert (len(left()), recorded) == (3, [])
    ended(PLAYING.put(finding), 157.0)
    assert len(left()) == 1
    [told] = recorded
    assert (told["kind"], told["code"]) == ("reason", "transition.next_too_late")
    assert told["numbers"] == {}
