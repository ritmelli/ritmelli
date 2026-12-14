import re

from ritmelli.kernel import Rejected

NAME = re.compile("[a-z][a-z-]{0,23}")


def icon(given: str | None, kept: str | None, /) -> str | Rejected | None:
    if given is None:
        return kept
    if given and not NAME.fullmatch(given):
        return Rejected("library.bad_icon")
    return given or None
