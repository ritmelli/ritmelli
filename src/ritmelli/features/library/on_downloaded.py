from dataclasses import replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import Anchor, PlaybackState, SwapAsked, Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.from_youtube import (
    downloaded_from_youtube,
    from_youtube,
)
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import ChannelWanted, DeckAsked, QueueState
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Downloaded
from ritmelli.storage.effects import AudioFile, SaveShelf


def _channel_lost(before: State, after: State, /) -> tuple[ChannelWanted, ...]:
    had, has = (
        any(each.channel for each in state[QueueState].items[:1])
        for state in (before, after)
    )
    return (ChannelWanted(),) if had and not has and prepared(after) else ()


@on(Downloaded)
def downloaded(state: State, event: Downloaded, /) -> Outcome[Result]:
    hit, library = event.hit, state[LibraryState]
    source, _, video = hit.ref.partition(":")
    youtube_id = video if source == "youtube" else None
    new = Record(
        video,
        hit.title,
        hit.duration,
        youtube_id,
        hit.thumb,
        hit.channel,
        event.added,
        from_youtube=event.of.ref == hit.ref and from_youtube(hit.ref),
    )
    shelf = library.shelf
    record = next((each for each in shelf if each.id == video), new)
    if record is new:
        shelf = (*shelf, *take_tempos((new,), state[AutoplayState].analyzed))
    downloads = tuple(
        replace(each, status="done", progress=1.0, record_id=video, label=record.title)
        if each.id == event.of.job
        else each
        for each in library.downloads
    )
    state = state.put(
        replace(library, shelf=shelf, downloads=downloads, youtube_down=False)
    )
    saved = SaveShelf(shelf, (AudioFile(video, event.file),))
    track = record_track(state, record)
    before, deck, autoplay = state, state[PlaybackState].track, state[AutoplayState]
    state = downloaded_from_youtube(state, event.of.ref, record)
    wanted = _channel_lost(before, state)
    if deck is not None and deck.ref == track.ref and not record.from_youtube:
        unsure = replace(deck, from_youtube=False)
        state = state.put(replace(state[PlaybackState], track=unsure))
    if deck is not None and deck.ref == event.of.ref and not deck.similar:
        if autoplay.found_of == hit.ref:
            state = state.put(replace(autoplay, seed_title=record.title))
        elif not VIDEO_KEY.fullmatch(video_of(state, deck.ref, deck.video)):
            state = follow(state, track)
    changed = (*wanted, *next_changed(before, state))
    on_air = positioned(state)
    if on_air is not None and on_air.ref == event.of.ref:
        return Outcome(state, effects=(saved,), events=(SwapAsked(video), *changed))
    match state[PlaybackState]:
        case PlaybackState(
            track=Track(ref, similar=similar, seed_title=seed_title),
            status="loading" | "paused" as status,
            repeat=repeat,
            anchor=Anchor(seconds=at),
        ) if ref == event.of.ref:
            asked = DeckAsked(
                replace(track, similar=similar, seed_title=seed_title),
                at,
                repeat,
                paused=status == "paused",
            )
            return Outcome(state, effects=(saved,), events=(asked, *changed))
        case _:
            return Outcome(state, effects=(saved,), events=changed)
