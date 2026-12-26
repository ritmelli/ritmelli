from typing import get_args

from ritmelli.ports.session.effects import (
    EndReason,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SessionVoiceChanged,
)

REASONS: dict[str, EndReason] = {each: each for each in get_args(EndReason)}


class ChildLine:
    @staticmethod
    def event_of(
        session: OpenSession, line: str, /
    ) -> SessionLinked | SessionLost | SessionVoiceChanged | SessionEnded | None:
        match line.split():
            case ["linked"]:
                return SessionLinked(session)
            case ["lost"]:
                return SessionLost(session)
            case ["voice", "open"]:
                return SessionVoiceChanged(session, None)
            case ["voice", blocked]:
                return SessionVoiceChanged(session, blocked)
            case ["ended", reason]:
                return SessionEnded(session, REASONS.get(reason, "failed"))
            case _:
                return None
