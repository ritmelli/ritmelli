from dataclasses import replace

from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.session.effects import SessionVoiceChanged


@on(SessionVoiceChanged)
def session_voice_changed(
    state: State, event: SessionVoiceChanged, /
) -> Outcome[Result]:
    session = state[SessionState]
    if session.current is None:
        return Outcome(state)
    match event.blocked:
        case "no_filter" | "unknown_mic" | "windows_mute" | "call_mute" as why:
            said = message(__name__, f"session.voice_blocked.{why}")
        case _:
            said = None
    current = replace(session.current, voice_blocked=said)
    return Outcome(state.put(replace(session, current=current)))
