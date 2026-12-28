from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_similar import ask_similar, radio_to_ask
from ritmelli.features.autoplay.ops.look_again import look_again
from ritmelli.features.autoplay.ops.next_hour import left_to_add, places
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.ops.unmeasured import unmeasured
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import SimilarFound


@on(SimilarFound)
def similar_found(state: State, event: SimilarFound, /) -> Outcome[Result]:
    autoplay, radio = replace(state[AutoplayState], asking_similar=False), event.of.ref
    answered = state.put(autoplay)
    other_base = not autoplay.found and radio_to_ask(answered) not in {None, radio}
    if not autoplay.on or other_base:
        return ask_similar(answered)
    place = places(state)
    queue = state[QueueState]
    queued = [(e, video_of(state, e.ref)) for e in queue.items]
    held = {place.get(ref) for _, ref in queued}
    kept = [each for at, each in enumerate(autoplay.found) if at in held]
    refs = {each.hit.ref for each in kept}
    new = (each for each in event.tracks if each.hit.ref not in refs)
    listed, last = (*kept, *new) or autoplay.found, autoplay.last_similar
    base = last if not listed and last is not None else radio
    if left_to_add(state):
        listed, base = autoplay.found, autoplay.found_of
    songs = {row.hit.ref: row for row in event.tracks if row.kind == "song"}
    listed = tuple(songs.get(row.hit.ref, row) for row in listed)
    items = tuple(
        replace(e, kind="song") if e.similar and ref in songs else e
        for e, ref in queued
    )
    answered = answered.put(replace(queue, items=items))
    listing = replace(autoplay, found=listed, found_of=base)
    ordered = order_by_tempo(answered.put(listing))
    first = next(iter(unmeasured(ordered.state)), None)
    waits = first in unanswered(ordered.state)
    looked: Outcome[Result] = (
        Outcome(ordered.state) if waits else look_again(ordered.state)
    )
    again = radio_to_ask(looked.state) == radio
    asked: Outcome[Result] = (
        Outcome(looked.state) if again else ask_similar(looked.state)
    )
    effects = (*ordered.effects, *looked.effects, *asked.effects)
    events = (*ordered.events, *looked.events)
    return replace(ordered, state=asked.state, effects=effects, events=events)
