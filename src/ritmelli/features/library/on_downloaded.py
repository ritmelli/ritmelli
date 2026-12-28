from dataclasses import replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.download import take_transfer
from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import Anchor, PlaybackState, SwapAsked, Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Downloaded
from ritmelli.storage.effects import AudioFile, DeleteAudio, SaveShelf


@on(Downloaded)
def downloaded(state: State, event: Downloaded, /) -> Outcome[Result]:
    state, restored = take_transfer(state, event.of.job)
    hit, library = event.hit, state[LibraryState]
    if restored:
        key = restored.id
        copy = AudioFile(key, event.file)
        if any(e.id == key for e in library.shelf):
            return Outcome(state, effects=(SaveShelf(library.shelf, (copy,)),))
        rows = pending(library)
        rows[key] = replace(rows[key], copy=copy)
        return Outcome(state.put(replace(library, removed=tuple(rows.values()))))
    source, _, video = hit.ref.partition(":")
    youtube_id = video if source == "youtube" else None
    files = (AudioFile(video, event.file),)
    new = Record(
        video,
        hit.title,
        hit.duration,
        youtube_id,
        hit.thumb,
        hit.channel,
        event.added,
        source_title=hit.title,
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
    saved = SaveShelf(shelf, files, ended=(event.of.ref,))
    replaced = record is new and video in pending(library)
    effects = (DeleteAudio(video, True), saved) if replaced else (saved,)
    track = record_track(state, record)
    before, deck, autoplay = state, state[PlaybackState].track, state[AutoplayState]
    if deck is not None and deck.ref == event.of.ref and not deck.similar:
        if autoplay.found_of == hit.ref:
            state = state.put(replace(autoplay, seed_title=record.title))
        elif not VIDEO_KEY.fullmatch(video_of(state, deck.ref, deck.video)):
            state = follow(state, track)
    changed = next_changed(before, state)
    on_air = positioned(state)
    if on_air is not None and on_air.ref == event.of.ref:
        return Outcome(state, effects=effects, events=(SwapAsked(video), *changed))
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
            return Outcome(state, effects=effects, events=(asked, *changed))
        case _:
            return Outcome(state, effects=effects, events=changed)
