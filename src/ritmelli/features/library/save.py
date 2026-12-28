"""Save a video to the shelf: it downloads, and the shelf gets its record when the
download ends. A video given by its id or link that is on the shelf already, or one
already downloading, does not download again. Any other text saves the first hit of a
search. While the shelf file did not open, a save refuses. As the POST /api/library
without play in `server.py:2055-2073` of `v0.7.0`."""

from dataclasses import dataclass

from ritmelli.features.library.ops.download import download
from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_id import video_target
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.sources.effects import SearchTracks


@command(roles={Role.PC, Role.PHONE}, example={"query": "one"})
@dataclass(frozen=True)
class Save(Command):
    """youtube_id, url or query is the video to save: its id, its link, or the text to
    search for it. One of them is needed; with more than one, the first counts.
    title is the label of a download by id or link, until the record has its own."""

    youtube_id: str | None = None
    url: str | None = None
    query: str | None = None
    title: str | None = None

    def apply(self, state: State, /) -> Outcome[Result]:
        target = (self.youtube_id or self.url or self.query or "").strip()
        blocked = read_only(state)
        if blocked or not target:
            key = "library.read_only" if blocked else "search.empty"
            return Outcome(state, rejected=Rejected(key))
        video, direct = video_target(target)
        if video is None and not target.startswith(("http://", "https://")):
            return Outcome(state, reply_on=SearchTracks(target, 1, 0, tag="save"))
        ref = f"youtube:{video or target}"
        if known := video or direct:
            running = (
                j.id for j in state[LibraryState].downloads if j.status == "running"
            )
            matches = (
                j for j in running if known in video_target(j.removeprefix("youtube:"))
            )
            ref = next(matches, ref)
        state, effects = download(state, ref, self.title or target)
        return Outcome(state, effects=effects)
