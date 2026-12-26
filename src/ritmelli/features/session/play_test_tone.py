"""Play a short beep in the microphone, in what the game hears, to test the path. The
reply says how many microphone filters read the app when the sound took the request. It
comes even when a mute gets there first, and then no beep plays. With the voice muted it
refuses, and no beep plays when the voice comes back.
As the POST /api/sinal in `server.py:2267-2271` of `v0.7.0`, which gave no count."""

from dataclasses import dataclass

from ritmelli.audio.effects import SendTestTone
from ritmelli.features.session.on_tone_sent import TonePlayed
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Command, Outcome, Rejected, Role, State, command


@command(roles={Role.PC, Role.REMOTE}, example={})
@dataclass(frozen=True)
class PlayTestTone(Command):
    def apply(self, state: State, /) -> Outcome[TonePlayed]:
        if state[VoiceState].muted:
            return Outcome(state, rejected=Rejected("session.voice_muted"))
        return Outcome(state, reply_on=SendTestTone())
