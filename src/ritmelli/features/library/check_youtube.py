"""Ask YouTube once whether it answers, and reply whether it is down. Any answer, even
an error page, clears `library.youtube_down`; a connection that fails or does not
answer in time sets it. A search that fails asks the same way, and a search that
answers or a download that ends clears it too."""

from dataclasses import dataclass

from ritmelli.features.library.on_got import Checked
from ritmelli.features.library.ops.youtube_check import youtube_check
from ritmelli.kernel import Command, Outcome, Role, State, command


@command(roles={Role.PC, Role.PHONE}, example={})
@dataclass(frozen=True)
class CheckYoutube(Command):
    def apply(self, state: State, /) -> Outcome[Checked]:
        return Outcome(state, reply_on=youtube_check())
