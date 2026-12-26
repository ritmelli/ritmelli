import json
from itertools import accumulate

from ritmelli.kernel import Constant

QUEUE_ITEMS = Constant(
    1000,
    "entries",
    why="An entry past these plays days later, and each one weighs on every snapshot.",
)
TEXT_MESSAGE_BYTES = Constant(
    1_048_576,
    "bytes",
    why="The server can refuse a message that reaches this, which ends the session.",
)
CUT_TEXT_LETTERS = Constant(
    1000,
    "letters",
    why="The app takes a title of any length, and one alone can fill a message.",
)
UNOPENED_BYTES = Constant(
    100_000,
    "bytes",
    why="A queue to cut is always longer: the names of its fields alone take more.",
)


def with_cut_texts(song: dict[str, object]) -> dict[str, object]:
    most = int(CUT_TEXT_LETTERS)
    return {k: v[:most] if isinstance(v, str) else v for k, v in song.items()}


class Cut:
    @staticmethod
    def shortened(message: str) -> str:
        """Keeps the first QUEUE_ITEMS entries of the queue of a snapshot.

        If the message still reaches TEXT_MESSAGE_BYTES, each text of the track and
        of the entries keeps its first CUT_TEXT_LETTERS, and then as many entries as
        fit stay. json.dumps escapes what is not ASCII, so each letter it gives is
        one byte.
        """
        if len(message) <= UNOPENED_BYTES:
            return message
        said = json.loads(message)
        queue = said["state"]["queue"]
        queue["items"] = queue["items"][: int(QUEUE_ITEMS)]
        shorter = json.dumps(said)
        if len(shorter) < TEXT_MESSAGE_BYTES:
            return shorter
        playback = said["state"]["playback"]
        playback["track"] = playback["track"] and with_cut_texts(playback["track"])
        entries = [with_cut_texts(entry) for entry in queue["items"]]
        queue["items"] = []
        bare = len(json.dumps(said)) - len(", ")
        ends = accumulate(len(f", {json.dumps(entry)}") for entry in entries)
        fit = sum(bare + end < TEXT_MESSAGE_BYTES for end in ends)
        queue["items"] = entries[:fit]
        return json.dumps(said)
