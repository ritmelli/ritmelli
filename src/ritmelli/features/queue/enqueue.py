"""Enqueue: the entry goes after the last one a person chose, and after the moved ones
that sit right behind it; with shuffle on and no next, at a random place up to there. A
video on the shelf goes as its record; one off it starts to download now, unless the
shelf file did not open. The remote queues by request, in mode queue. An idle deck, or
one whose track ended, plays the entry now, unless the app is closing.
One that waits for the internet does so for a shelf record.
See `server.py:452-481` of `v0.7.0`, `server.py:1267-1350` of `v0.7.0` and
`comandos.py:162-192` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.entry_of import entry_of
from ritmelli.features.queue.ops.from_youtube import pasted_from_youtube
from ritmelli.features.queue.ops.keep_trying import make_way
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.features.queue.ops.thumb import thumb
from ritmelli.features.queue.ops.too_long import too_long
from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command


@dataclass(frozen=True)
class Queued(Result):
    qid: str
    position: int
    playing: bool


def _entry_of(state: State, record: Record, /) -> Entry:
    entry = entry_of(record_track(state, record))
    return replace(
        entry,
        album_title=record.album_title,
        album_artist=record.album_artist,
        video=entry.video if record.from_youtube else None,
    )


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Enqueue(Command):
    """id is a record of the shelf. youtube_id is a YouTube video, and url a link, in
    place of an id. title, channel, thumb and duration, in seconds up to a day, tell of
    a video off the shelf. next puts the entry right after the deck."""

    id: str | None = None
    youtube_id: str | None = None
    url: str | None = None
    title: str | None = None
    channel: str | None = None
    thumb: str | None = None
    duration: float | None = None
    next: bool = False

    def apply(self, state: State, /) -> Outcome[Queued]:
        found = self._entry(state)
        if isinstance(found, Rejected):
            return Outcome(state, rejected=found)
        before = state
        state = make_way(state, found.ref)
        state, entry = numbered(state, found)
        state, at = place(state, entry, self.next)
        asked = (DownloadAsked(entry.ref, entry.title),) if entry.job else ()
        idle = state[PlaybackState].status in ("idle", "ended")
        played = advance(state, qid=entry.qid) if idle else None
        ordered = order_by_tempo(state if played is None else played[0])
        state, asked = ordered.state, (*asked, *ask_album_tracks(ordered))
        if played is None:
            queued = Queued(entry.qid, at + 1, playing=False)
            events = (*asked, *next_changed(before, state), TempoAsked())
            return Outcome(state, events=events, result=queued)
        queued = Queued(entry.qid, at + 1, playing=True)
        events = (*asked, DeckChanged(moved=True))
        return Outcome(state, (played[2],), events, result=queued)

    def _entry(self, state: State, /) -> Entry | Rejected:
        if self.id is not None:
            shelf = [each for each in state[LibraryState].shelf if each.id == self.id]
            if not shelf:
                return Rejected("queue.not_on_shelf")
            return _entry_of(state, shelf[0])
        target = self.youtube_id or self.url
        if target is None:
            return Rejected("queue.nothing_to_queue")
        if self.duration is not None and self.duration < 0:
            return Rejected("queue.bad_duration")
        if too_long(self.duration):
            return Rejected("queue.too_long")
        return self._video(state, target)

    def _video(self, state: State, target: str, /) -> Entry | Rejected:
        video = video_id(target)
        record = shelved(state, video) if video else None
        if record:
            return _entry_of(state, record)
        if not (video or target.startswith(("http://", "https://"))):
            return Rejected("queue.bad_video")
        ref = f"youtube:{video or target}"
        title = self.title or target
        job = None if read_only(state) else ref
        return Entry(
            "",
            ref,
            title,
            self.duration,
            self.channel,
            self.thumb or thumb(video),
            job,
            tempo=tempo_of(state, ref),
            video=video,
            from_youtube=pasted_from_youtube(target),
        )
