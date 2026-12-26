from ritmelli.kernel import Emit, runs
from ritmelli.ports.session.effects import (
    CloseSession,
    OpenSession,
    SessionEnded,
    SetSessionVoice,
)


@runs(OpenSession, rail="general")
def open_session(effect: OpenSession, emit: Emit, /) -> None:
    emit(SessionEnded(effect, "off"))


@runs(CloseSession, rail="general")
def close_session(_effect: CloseSession, _emit: Emit, /) -> None:
    pass


@runs(SetSessionVoice, rail="general")
def set_session_voice(_effect: SetSessionVoice, _emit: Emit, /) -> None:
    pass
