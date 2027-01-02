from ritmelli.kernel import Emit, runs
from ritmelli.storage.effects import (
    AudioFound,
    AudioMissing,
    AudioReleased,
    DeleteAudio,
    EndUndo,
    FindAudio,
    SaveAlbumTracks,
    SaveLoudness,
    SavePhones,
    SaveSettings,
    SaveShelf,
    SaveTempos,
)

saved: dict[str, float | bool | str | None] = {}
shelves: list[SaveShelf] = []
deleted: list[DeleteAudio] = []
undo_ended: list[EndUndo] = []
released: list[AudioReleased] = []
phones: list[SavePhones] = []
album_tracks: list[SaveAlbumTracks] = []
loudness: list[SaveLoudness] = []
tempos: list[SaveTempos] = []


@runs(SaveSettings, rail="storage")
def save_settings(effect: SaveSettings, _emit: Emit, /) -> None:
    saved[effect.name] = effect.value


@runs(SaveShelf, rail="storage")
def save_shelf(effect: SaveShelf, _emit: Emit, /) -> None:
    shelves.append(effect)


@runs(FindAudio, rail="storage")
def find_audio(effect: FindAudio, emit: Emit, /) -> None:
    if effect.record == "mock:missing":
        emit(AudioMissing(effect))
    else:
        emit(AudioFound(effect, f"memory:shelf:{effect.record}"))


@runs(DeleteAudio, rail="storage")
def delete_audio(effect: DeleteAudio, _emit: Emit, /) -> None:
    deleted.append(effect)


@runs(EndUndo, rail="storage")
def end_undo(effect: EndUndo, _emit: Emit, /) -> None:
    undo_ended.append(effect)


@runs(AudioReleased, rail="storage")
def audio_released(effect: AudioReleased, _emit: Emit, /) -> None:
    released.append(effect)


@runs(SavePhones, rail="storage")
def save_phones(effect: SavePhones, _emit: Emit, /) -> None:
    phones.append(effect)


@runs(SaveAlbumTracks, rail="storage")
def save_album_tracks(effect: SaveAlbumTracks, _emit: Emit, /) -> None:
    album_tracks.append(effect)


@runs(SaveLoudness, rail="storage")
def save_loudness(effect: SaveLoudness, _emit: Emit, /) -> None:
    loudness.append(effect)


@runs(SaveTempos, rail="storage")
def save_tempos(effect: SaveTempos, _emit: Emit, /) -> None:
    tempos.append(effect)
