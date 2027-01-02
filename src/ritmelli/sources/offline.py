"""Whether a failure is of the connection of this PC and not of the source. A source
tells only a text, so the words decide: those of Python and of the libraries, and those
of the app for a source that took too long. The text stays on the PC. A record takes
only the yes or the no."""

import re

NO_CONNECTION = re.compile(
    r"getaddrinfo|HTTPSConnection|urlopen error|timed out|didn't answer in"
    r"|Connection (?:aborted|broken)|UNEXPECTED_EOF|WRONG_VERSION_NUMBER|more expected"
    r"|EOF occurred in violation|CERTIFICATE_VERIFY_FAILED|HANDSHAKE_FAILURE"
    r"|Error reading response"
)


def offline(text: str) -> bool:
    return NO_CONNECTION.search(text) is not None
