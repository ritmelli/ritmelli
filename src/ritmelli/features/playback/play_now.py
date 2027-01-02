"""Play a video now, from the start and never on top: one on the shelf from its file,
or from its stream when the file is gone, and another from its stream while the shelf
downloads it. A text plays the first hit of a search. While the shelf file did not
open, the video plays from its stream alone. The track that leaves the deck goes to the
history. Once the app is closing, nothing plays.
As `server.py:2055-2076` of `v0.7.0`."""

from dataclasses import dataclass

from ritmelli.features.playback.ops.play_video import play_video
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import pasted_from_youtube
from ritmelli.features.queue.ops.thumb import thumb
from ritmelli.features.queue.ops.too_long import too_long
from ritmelli.features.queue.ops.video_id import video_id
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.sources.effects import SearchTracks


@command(roles={Role.PC, Role.PHONE}, example={"query": "one"})
@dataclass(frozen=True)
class PlayNow(Command):
    """youtube_id, url or query names the video, the first one given: its id, its link,
    or a text to search.
    title, channel, thumb and duration, in seconds up to a day, are what the deck shows
    of a video by id or link that the shelf lacks."""

    youtube_id: str | None = None
    url: str | None = None
    query: str | None = None
    title: str | None = None
    channel: str | None = None
    thumb: str | None = None
    duration: float | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        if self.duration is not None and self.duration < 0:
            return Outcome(state, rejected=Rejected("playback.bad_duration"))
        if too_long(self.duration):
            return Outcome(state, rejected=Rejected("playback.too_long"))
        target = (self.youtube_id or self.url or self.query or "").strip()
        if not target:
            return Outcome(state, rejected=Rejected("playback.nothing_to_play"))
        video = video_id(target)
        if video is None and not target.startswith(("http://", "https://")):
            return Outcome(state, reply_on=SearchTracks(target, 1, 0))
        ref, title = f"youtube:{video or target}", self.title or target
        asked = Track(
            ref,
            title,
            self.duration,
            self.channel,
            self.thumb or thumb(video),
            from_youtube=pasted_from_youtube(target),
        )
        return Outcome(state, events=play_video(state, asked))
