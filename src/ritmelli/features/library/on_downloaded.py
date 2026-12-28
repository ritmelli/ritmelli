from dataclasses import replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.download import take_transfer
from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState, SwapAsked, Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import RecordReady
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Downloaded
from ritmelli.storage.effects import AudioFile, DeleteAudio, SaveShelf


@on(Downloaded)
def downloaded(state: State, event: Downloaded, /) -> Outcome[Result]:
    state, restored = take_transfer(state, event.of.job)
    hit, library = event.hit, state[LibraryState]
    source, _, video = hit.ref.partition(":")
    shelf = library.shelf
    record = next((each for each in shelf if each.id == video), None)
    rows = pending(library)
    audio = AudioFile(restored.id if restored else video, event.file)
    files: tuple[AudioFile, ...] = (audio,)
    if restored or (record and video in rows):
        rows[audio.record] = replace(rows[audio.record], copy=audio)
        library = replace(library, removed=tuple(rows.values()))
        if restored:
            return Outcome(state.put(library))
        files = ()
    replaced = record is None and video in rows
    if record is None:
        new = Record(
            video,
            hit.title,
            hit.duration,
            video if source == "youtube" else None,
            hit.thumb,
            hit.channel,
            event.added,
            source_title=hit.title,
        )
        (record,) = take_tempos((new,), state[AutoplayState].analyzed)
        shelf = (*shelf, record)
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
    effects = (DeleteAudio(video, True), saved) if replaced else (saved,)
    before, deck, autoplay = state, state[PlaybackState].track, state[AutoplayState]
    if deck is not None and deck.ref == event.of.ref and not deck.similar:
        if autoplay.found_of == hit.ref:
            state = state.put(replace(autoplay, seed_title=record.title))
        elif not VIDEO_KEY.fullmatch(video_of(state, deck.ref, deck.video)):
            state = follow(state, record_track(state, record))
    changed = next_changed(before, state)
    on_air = positioned(state)
    if on_air is not None and on_air.ref == event.of.ref:
        return Outcome(state, effects=effects, events=(SwapAsked(video), *changed))
    match state[PlaybackState]:
        case PlaybackState(Track(ref), starting=True) as waiting if ref == event.of.ref:
            ready = RecordReady(ref, record, waiting.error)
            return Outcome(state, effects=effects, events=(ready, *changed))
        case _:
            return Outcome(state, effects=effects, events=changed)
