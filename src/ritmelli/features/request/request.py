"""Request: search songs for the text, and videos when no song comes back; pick one
hit, and play it now or put it in the queue. A text that starts with the http:// or
https:// address of YouTube and holds an id LINK finds skips the songs: its hit is the
video of that id.
A hit the deck plays, loads or holds paused stays there, and goes on when paused.
Otherwise a paused deck makes the mode now. A hit in the queue is never added twice:
now plays that entry, queue answers with its place. For queue, a video only a similar
entry holds counts as a new hit, which replaces that entry and, in the queue, keeps its
qid. It keeps its place too when that is ahead of the end of the entries a person chose
and of the moved ones right behind the last. A new hit over a day is refused; any other
plays now when the deck is idle or ended. Once the app is closing, nothing plays. The
reply says what happened, with the title and the place."""

import re
from dataclasses import dataclass
from typing import Literal

from ritmelli.features.queue.ops.video_id import LINK
from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.kernel import Command, Constant, Outcome, Rejected, Role, State, command
from ritmelli.sources.effects import FindSongs, SearchTracks

HITS = Constant(
    3, "hits", why="The remote searched for three hits and took the first one."
)
OTHER_HITS = Constant(
    8, "hits", why="The remote searched for eight hits to pass over those heard."
)
EXACT_HITS = Constant(
    5, "hits", why="The remote searched for five hits to pass over the versions."
)
YOUTUBE = re.compile(r"https?://(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be)/")


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"text": "zzz"})
@dataclass(frozen=True)
class Request(Command):
    """text is what to search for, and the spaces at its ends do not count.
    mode now plays the hit in place of the deck.
    another skips videos of recommendations you removed or Autoplay skipped after
    a refusal. It also skips hits on the deck, in the queue or played, and any other
    version of the song on the deck. Without another, exact_title prefers a hit that
    is not a live, remix or other version the text does not name. Neither counts for a
    text that skips the songs."""

    TIMEOUT = Constant(30.0, "s", why="A request waits on a search, as a search does.")

    text: str
    mode: Literal["now", "queue"] = "now"
    another: bool = False
    exact_title: bool = False

    def apply(self, state: State, /) -> Outcome[Requested]:
        text = self.text.strip()
        if not text:
            return Outcome(state, rejected=Rejected("request.empty"))
        if YOUTUBE.match(text) and LINK.search(text):
            return Outcome(state, reply_on=SearchTracks(text, 1, 0, tag=self.mode))
        choice, hits = (
            ("another", OTHER_HITS)
            if self.another
            else ("exact", EXACT_HITS)
            if self.exact_title
            else ("", HITS)
        )
        tag = f"{self.mode} {choice}".rstrip()
        searched = FindSongs(text, int(hits), tag=tag)
        return Outcome(state, reply_on=searched)
