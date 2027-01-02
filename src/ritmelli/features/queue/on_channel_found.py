from dataclasses import replace

from ritmelli.features.autoplay.ops.songs import leave_out_songs
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.drop_similar import drop_same_song
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.wants_channel import wants_channel
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ChannelFound


@on(ChannelFound)
def channel_found(state: State, event: ChannelFound, /) -> Outcome[Result]:
    before, deck, ref = state, state[PlaybackState], event.of.ref
    if deck.track is not None and wants_channel(deck.track) == ref:
        named = replace(deck.track, channel=event.channel)
        told = leave_out_songs(state.put(replace(deck, track=named)), (named,))
        state = drop_same_song(told, named)
    queue = state[QueueState]
    items = tuple(
        replace(each, channel=event.channel) if wants_channel(each) == ref else each
        for each in queue.items
    )
    state = state.put(replace(queue, items=items))
    return Outcome(state, events=next_changed(before, state))
