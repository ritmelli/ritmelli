from dataclasses import dataclass

from ritmelli.features.autoplay.state import VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import DownloadAsked, Record, VideoLoudness
from ritmelli.features.pairing.state import Phone
from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class SaveSettings(Effect):
    """name is <feature>.<field> of a slice, as in catalog/; at the next start the slice
    begins with value."""

    name: str
    value: float | bool | str | None


@dataclass(frozen=True)
class AudioFile:
    record: str
    name: str


@dataclass(frozen=True)
class SaveShelf(Effect):
    """A limited number of the next starts ask again for each download asked, until it
    is ended. The write that puts its record on the shelf ends it. A record that is back
    on the shelf before its EndUndo, with none of files, gets the file it had."""

    shelf: tuple[Record, ...]
    files: tuple[AudioFile, ...] = ()
    asked: tuple[DownloadAsked, ...] = ()
    ended: tuple[str, ...] = ()


@dataclass(frozen=True)
class SaveTurned(Event, feature="library"):
    """A save of file, such as library/shelf.json, failed and left a change unsaved, or
    none is unsaved now. Each save writes the whole file, so one that works takes the
    changes lost before; or the changes were put back."""

    file: str
    unsaved: bool


@dataclass(frozen=True)
class FindAudio(Effect):
    record: str


@dataclass(frozen=True)
class AudioFound(Event):
    of: FindAudio
    stream: str


@dataclass(frozen=True)
class AudioMissing(Event):
    of: FindAudio


@dataclass(frozen=True)
class DeleteAudio(Effect):
    """A file that goes before the EndUndo of its record waits for it, as told there.

    With in_use, the file waits for the AudioReleased of its stream, and goes then
    unless the shelf or the library of v0.7.0 lists it, or it lost the date that the
    delete gave it, as with another file put over it. One still there as the app closes
    goes at a later start, unless one of those holds, its deletion was not noted beside
    it, or a save after the delete asked for its record or a link that gives no id.

    In the same run, that save keeps the file only until the disk has the record on the
    shelf again with another file, which is there. Then the next DeleteAudio of the
    record takes each file from before too, and only those while it is on the shelf.
    Once the disk has the shelf, the last file of the record does not wait for the sound
    when no FindAudio gave it and one gave another file of the record."""

    record: str
    in_use: bool


@dataclass(frozen=True)
class EndUndo(Effect):
    """The file of a deleted record goes now, or as the sound or an analysis lets go of
    it. One let go of before this waits as <name>.undo, which no download takes, and the
    next start ends that too. A record back on the shelf with no file gets it instead.
    It does not wait if the disk refuses that name or a file of the person has it."""

    record: str


@dataclass(frozen=True)
class AudioReleased(Effect):
    """The sound let go of stream, so a DeleteAudio that waited for it goes on."""

    stream: str


@dataclass(frozen=True)
class SavePhones(Effect):
    phones: tuple[Phone, ...]


@dataclass(frozen=True)
class SaveAlbumTracks(Effect):
    looked_up: tuple[VideoAlbumTrack, ...]


@dataclass(frozen=True)
class SaveLoudness(Effect):
    loudness: tuple[VideoLoudness, ...]


@dataclass(frozen=True)
class SaveTempos(Effect):
    analyzed: tuple[VideoTempo, ...]
