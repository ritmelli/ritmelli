"""Stop a download that is running. Of an endless source, what it recorded so far
goes to the shelf as a record; of any other, nothing stays."""

from dataclasses import dataclass

from ritmelli.kernel import Command, Role, command


@command(roles={Role.PC, Role.PHONE}, example=None)
@dataclass(frozen=True)
class StopDownload(Command):
    """id is the download, such as "youtube:" and the id or the link of the video."""

    id: str
