from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ChannelFound


@on(ChannelFound)
def channel_found(state: State, event: ChannelFound, /) -> Outcome[Result]:
    deck, queue, ref = state[PlaybackState], state[QueueState], event.of.ref
    if deck.track is not None and wants_channel(deck.track) == ref:
        named = replace(deck.track, channel=event.channel)
        state = state.put(replace(deck, track=named))
    items = tuple(
        replace(each, channel=event.channel) if wants_channel(each) == ref else each
        for each in queue.items
    )
    return Outcome(state.put(replace(queue, items=items)))
