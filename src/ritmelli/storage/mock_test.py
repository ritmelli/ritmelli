from dataclasses import FrozenInstanceError

import pytest

from ritmelli.features.autoplay.state import VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import Record, Tempo, VideoLoudness
from ritmelli.kernel import Event
from ritmelli.storage.effects import (
    AudioFile,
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
from ritmelli.storage.mock import (
    album_tracks,
    audio_released,
    delete_audio,
    deleted,
    end_undo,
    find_audio,
    loudness,
    phones,
    released,
    save_album_tracks,
    save_loudness,
    save_phones,
    save_settings,
    save_shelf,
    save_tempos,
    saved,
    shelves,
    tempos,
    undo_ended,
)


def test_the_mock_keeps_the_value_by_its_name_and_emits_nothing() -> None:
    events: list[Event] = []
    save_settings(SaveSettings("mix.volume", 0.7), events.append)
    assert (saved, events) == ({"mix.volume": 0.7}, [])


def test_the_mock_keeps_each_shelf_with_its_new_files_and_emits_nothing() -> None:
    record = Record(
        "fixture0001", "One", 180.0, None, None, None, "2000-01-01T00:00:00"
    )
    shelf = SaveShelf((record,), (AudioFile("fixture0001", "a.webm"),), (), ("b",))
    events: list[Event] = []
    save_shelf(shelf, events.append)
    assert (shelves, events) == ([shelf], [])


def test_an_audio_file_is_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        delattr(AudioFile("fixture0001", "fixture0001.webm"), "name")


def test_the_mock_keeps_the_phones_album_tracks_loudness_and_tempos() -> None:
    looked_up = SaveAlbumTracks((VideoAlbumTrack("youtube:fixture0012", None),))
    measured = SaveLoudness((VideoLoudness("youtube:fixture0012", -9.8),))
    analyzed = SaveTempos((VideoTempo("youtube:fixture0012", Tempo(98.0, None)),))
    events: list[Event] = []
    save_phones(SavePhones(()), events.append)
    save_album_tracks(looked_up, events.append)
    save_loudness(measured, events.append)
    save_tempos(analyzed, events.append)
    kept = (phones, album_tracks, loudness, tempos, events)
    assert kept == ([SavePhones(())], [looked_up], [measured], [analyzed], [])


def test_the_mock_keeps_each_step_of_a_delete_and_emits_nothing() -> None:
    delete = DeleteAudio("fixture0001", in_use=True)
    end = EndUndo("fixture0001")
    release = AudioReleased("memory:shelf:fixture0001")
    events: list[Event] = []
    delete_audio(delete, events.append)
    audio_released(release, events.append)
    end_undo(end, events.append)
    assert (deleted, released, undo_ended) == ([delete], [release], [end])
    assert events == []


def test_the_mock_finds_the_audio_of_a_record_and_misses_mock_missing() -> None:
    found, missing = FindAudio("fixture0001"), FindAudio("mock:missing")
    events: list[Event] = []
    find_audio(found, events.append)
    find_audio(missing, events.append)
    assert events == [
        AudioFound(found, "memory:shelf:fixture0001"),
        AudioMissing(missing),
    ]
