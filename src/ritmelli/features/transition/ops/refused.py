"""Whether the source said no to the song. A failure of the connection is no answer, nor
is one of this app: a lookup it stopped, or a source that quit or did not start. A text
that a broken connection can give too is no answer either. The text of the failure
decides, as in `ritmelli.sources.offline`."""

import re

from ritmelli.sources.offline import offline

NO_ANSWER = re.compile(
    r"no longer requested|quit without an answer|\[(?:Errno|WinError) "
    r"|\[SSL|SSLError|SSLV3_|Error reading response"
    r"|Failed to extract any player response"
)


def refused(reason: str, /) -> bool:
    return not offline(reason) and NO_ANSWER.search(reason) is None
