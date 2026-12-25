"""The link of a session: its address, then the invite. Any page can open one, so what
follows the address can be any text: this only takes it out of the link."""

SESSION = "ritmelli://session/"


def invite_in(link: str, /) -> str | None:
    return link.removeprefix(SESSION) if link.startswith(SESSION) else None
