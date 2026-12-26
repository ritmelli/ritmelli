import sys
from collections.abc import Sequence

from ritmelli.machine.url_scheme import invite_in
from ritmelli.transports import run


def main(args: Sequence[str]) -> int:
    invite = invite_in(args[0]) if len(args) == 1 else None
    if invite is None:
        print("--link takes one session link", file=sys.stderr)
        return run.UNKNOWN
    return run.opened(invite)
