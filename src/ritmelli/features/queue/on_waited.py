from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState, SkipExpired, StreamAsked
from ritmelli.kernel import Message, Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import FindChannel


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    if event.of.lane == "queue.skip":
        pending = state[PlaybackState].backup
        return Outcome(state, events=tuple(map(SkipExpired, pending)))
    if event.of.lane == "queue.again":
        return _tried_again(state, event.of)
    if event.of.lane == "deck.load":
        return Outcome(state, events=(StreamAsked(),))
    deck_and_next = (state[PlaybackState].track, *state[QueueState].items[:1])
    refs = [ref for t in deck_and_next if t is not None and (ref := wants_channel(t))]
    return Outcome(state, effects=tuple(map(FindChannel, dict.fromkeys(refs))))


def _tried_again(state: State, again: Wait, /) -> Outcome[Result]:
    match state[PlaybackState]:
        case PlaybackState(status="idle", error=Message(key="queue.play_failed")):
            waits = (again,) if state[AutoplayState].on else ()
            return went_on(errored(state, None)) or Outcome(state, effects=waits)
        case _:
            return Outcome(state)
