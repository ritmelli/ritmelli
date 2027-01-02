"""Autoplay: while it is on, up to 5 similar tracks sit at the end of the queue. When a
YouTube video a person chose goes on the deck from the queue, a play or a request, they
leave, unless it is the video that left the deck last, and the list empties until the
radio of that video, a record of the shelf by its video, answers. Previous keeps them.
One a person moved stays where it was put, named only as similar, unless it is that same
video, or the lookups so far give both the same album track.
The room fills from the list while it has a track left to add: none a person took out,
none that played, none on the deck or in the queue, and no video an album track replaced
in this session. With none left, the radio of the last similar track that started
becomes the list, unless the list is that radio already. One radio is asked at a time,
and after a failed one the queue can run out. On fills the room the same way; off takes
the similar entries out, and the one a skip waits for no longer plays by itself. It is
saved, and a new install starts with it on.
The room takes no album track that the lookups so far give a video that stays out, nor
another video with its title once that video is on the deck, started or was taken out by
a person. One that came before the title or the channel of the link on the deck leaves
once that comes, unless moved.
It also takes none with the title and an artist of a song that is here. When a lookup
gives a song, the similar entries of it that nobody moved leave if it is on the deck, or
if a person chose or moved it in the queue. If not, one of them stays, but all can leave
once a person took the song out, or once one with its title is on the deck or started.
A similar track that its source refuses while the app prepares it leaves the queue for
this session when another similar one is behind it, up to a limit during one track. One
a person moved, or that previous put back, stays.
See `automatico.py:76-83` of `v0.7.0`, `automatico.py:114-129` of `v0.7.0`,
`automatico.py:210-238` of `v0.7.0`, `server.py:588-589` of `v0.7.0` and
`server.py:2240-2242` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_similar import ask_similar
from ritmelli.features.autoplay.ops.look_again import look_again
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.drop_similar import drop_similar
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.waits_for_similar import ends_wait
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.storage.effects import SaveSettings


@command(roles={Role.PC, Role.PHONE}, example={"on": True})
@dataclass(frozen=True)
class Autoplay(Command):
    """on turns autoplay on when true and off when false."""

    on: bool

    def apply(self, state: State, /) -> Outcome[Result]:
        switched = state.put(replace(state[AutoplayState], on=self.on))
        kept = switched if self.on else ends_wait(drop_similar(switched))
        filled = order_by_tempo(kept)
        asked = ask_similar(filled.state)
        saved = SaveSettings("autoplay.on", self.on)
        looked = look_again(asked.state)
        effects = (saved, *asked.effects, *filled.effects, *looked.effects)
        events = (*next_changed(state, kept), *filled.events, *looked.events)
        return Outcome(looked.state, effects=effects, events=events)
