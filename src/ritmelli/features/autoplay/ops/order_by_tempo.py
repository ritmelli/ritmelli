import math
from dataclasses import replace

from ritmelli.features.autoplay.ops.artists import artists
from ritmelli.features.autoplay.ops.ask_album_tracks import next_album_lookups
from ritmelli.features.autoplay.ops.next_hour import next_hour, places
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import AT_END, REACH, SAME_ARTIST
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.waits_for_similar import waits_for_similar
from ritmelli.features.queue.state import Entry, QueueState, SimilarOrderedAfterEnd
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import Similar


def _cost(tempo: Tempo | None, cursor: float | None, no_beat: bool, /) -> float:
    if tempo is None or tempo.start is None or cursor is None:
        return 2.0
    rise = (math.log2(tempo.start) - math.log2(cursor)) % 1.0
    if no_beat:
        return 3.0 + rise
    if rise <= REACH:
        return rise
    if 1.0 - rise <= REACH:
        return 1.0 + (1.0 - rise)
    return 3.0 + rise


def _free(entry: Entry, held: str | None, /) -> bool:
    return entry.similar and not entry.pinned and entry.qid != held


def _tempo(state: State, item: Entry | Track, /) -> Tempo | None:
    deck = state[PlaybackState].track
    if deck is not None and deck.ref == item.ref and deck.tempo is not None:
        return deck.tempo
    return tempo_of(state, item.ref, item.video)


def _climb(
    state: State, left: list[Entry], before: list[Entry | Track], room: int, /
) -> list[Entry]:
    tempos = [_tempo(state, each) for each in before]
    nearest = next(iter(tempos), None)
    sides = [each.end or each.start for each in tempos if each is not None]
    known = next((bpm for bpm in sides if bpm is not None), None)
    cursor = known if nearest is not None else None
    no_beat = nearest is not None and nearest.end is None
    last = next((artists(each) for each in before), frozenset[str]())
    chosen: list[Entry] = []
    while left and len(chosen) < room:
        costs = [
            _cost(_tempo(state, each), cursor, no_beat)
            + SAME_ARTIST * bool(artists(each) & last)
            for each in left
        ]
        pick = left.pop(costs.index(min(costs)))
        chosen.append(pick)
        last, tempo = artists(pick), _tempo(state, pick)
        if tempo is not None:
            cursor = tempo.end or tempo.start or cursor
            no_beat = tempo.end is None
    return chosen


def _ordered(state: State, hour: bool, /) -> State:
    queue, track = state[QueueState], state[PlaybackState].track
    items, start = queue.items, len(queue.items)
    first = items[0].qid if items else None
    held = first if first == state[TransitionState].qid else None
    while start and _free(items[start - 1], held):
        start -= 1
    deck = [track] if track is not None else []
    room = int(AT_END) - sum(each.similar for each in items[:start])
    pool = next_hour(state, items[start:], room) if hour else [*items[start:]]
    before = [*reversed(items[:start]), *deck]
    filled, chosen = state, list[Entry]()
    for each in _climb(state, pool, before, room if hour else len(pool)):
        filled, entry = (filled, each) if each.qid else numbered(filled, each)
        chosen.append(entry)
    moved = {each.qid for each in items[start:]}
    kept = tuple(qid for qid in queue.built_order if qid not in moved)
    order = (*kept, *(each.qid for each in chosen)) if queue.shuffle else ()
    left = replace(filled[QueueState], items=(*items[:start], *chosen))
    return filled.put(replace(left, built_order=order))


def _named(row: Similar, channel: str | None, /) -> Similar:
    return replace(row, hit=replace(row.hit, channel=row.hit.channel or channel))


def order_by_tempo(state: State, /) -> Outcome[Result]:
    autoplay, items = state[AutoplayState], state[QueueState].items
    place = places(state)
    mine = {
        place.get(video_of(state, each.ref, each.video))
        for each in items
        if not each.similar
    }
    told = {video_of(state, each.ref): each.channel for each in items}
    rows = (each for at, each in enumerate(autoplay.found) if at not in mine)
    found = tuple(_named(each, told.get(each.hit.ref)) for each in rows)
    if found != autoplay.found:
        state = state.put(replace(autoplay, found=found))
    ordered = _ordered(state, autoplay.on)
    asked = next_album_lookups(ordered)
    told = (SimilarOrderedAfterEnd(),) if waits_for_similar(state) else ()
    events = (*next_changed(state, asked.state), *told)
    return Outcome(asked.state, effects=asked.effects, events=events)
