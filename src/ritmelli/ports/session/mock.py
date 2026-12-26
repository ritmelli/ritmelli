from typing import get_args

from ritmelli.kernel import Emit, runs
from ritmelli.ports.session.effects import (
    CloseSession,
    EndReason,
    OpenSession,
    SessionEnded,
    SessionLinked,
    SessionLost,
    SetSessionVoice,
)


@runs(OpenSession, rail="general")
def open_session(effect: OpenSession, emit: Emit, /) -> None:
    emit(SessionLinked(effect))
    start = effect.invite.partition("-")[0]
    if start == "dropped":
        emit(SessionLost(effect))
    for reason in get_args(EndReason):
        if start == reason:
            emit(SessionEnded(effect, reason))


@runs(SetSessionVoice, rail="general")
def set_session_voice(_effect: SetSessionVoice, _emit: Emit, /) -> None:
    pass


@runs(CloseSession, rail="general")
def close_session(_effect: CloseSession, _emit: Emit, /) -> None:
    pass
