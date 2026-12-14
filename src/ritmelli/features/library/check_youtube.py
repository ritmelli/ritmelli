"""Ask YouTube once whether it answers, and reply whether it is down. Any answer, even
an error page, clears `library.youtube_down`; a connection that fails or does not
answer in time sets it."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC, Role.PHONE}, example=None)
@dataclass(frozen=True)
class CheckYoutube(Command): ...
