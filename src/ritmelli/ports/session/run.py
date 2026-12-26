import contextlib
import json
import sys
import threading
from collections.abc import Callable
from queue import SimpleQueue
from typing import NamedTuple

from ritmelli.kernel import Constant, Emit, runs
from ritmelli.ports.process.child import app_argv, open_child
from ritmelli.ports.session.effects import (
    CloseSession,
    OpenSession,
    SessionEnded,
    SetSessionVoice,
)
from ritmelli.ports.session.lines import ChildLine

SESSION_STOP_S = Constant(
    2,
    "s",
    why="Longer than a child takes to say goodbye to the relay, and short, because the"
    " other effects of the rail wait meanwhile. A child alive by then is killed.",
)


class Setup(NamedTuple):
    """What a session child needs: the relay, the version of this app, its port on this
    PC, the token of the `remote` role and the folder of `ring.layout.json`."""

    relay: str
    app: str
    port: int
    remote: str
    abi: str


def log_unknown(_line: str) -> None:
    """Without the text of the line, which can hold the invite or the token."""
    print("session: unknown line", file=sys.stderr)


class SessionChild:
    def __init__(self, effect: OpenSession, emit: Emit) -> None:
        self.effect = effect
        self.emit = emit
        self.over = False
        self.emitting = threading.Lock()
        self.unsent = SimpleQueue[str | None]()
        self.child = open_child(app_argv("--session"), self.heard, log_unknown, None)
        threading.Thread(target=self.write, daemon=True).start()

    def heard(self, line: str | None) -> None:
        if line is None:
            self.unsent.put(None)
            line = "ended crashed"
        event = ChildLine.event_of(self.effect, line)
        if event is None:
            log_unknown(line)
            return
        with self.emitting:
            if not self.over:
                self.over = isinstance(event, SessionEnded)
                self.emit(event)

    def write(self) -> None:
        """The only thread that writes to the child or closes its input: one that does
        not read holds both. A child that quit is not told: its output already ended."""
        with contextlib.suppress(OSError):
            while (line := self.unsent.get()) is not None:
                self.child.send(line)
        self.child.close()

    def leave(self, *orders: str) -> None:
        with self.emitting:
            self.over = True
        for order in (*orders, None):
            self.unsent.put(order)
        if self.child.wait(SESSION_STOP_S) is None:
            self.child.kill("late")
            self.child.wait(SESSION_STOP_S)


prepared: tuple[Setup, Callable[[], bool]] | None = None
session_children: list[SessionChild] = []


def prepare(setup: Setup, ready: Callable[[], bool]) -> None:
    global prepared
    prepared = setup, ready


def leave(*orders: str) -> None:
    with contextlib.suppress(IndexError):
        session_children.pop().leave(*orders)


def stop() -> None:
    """The app is closing: ends the child, also one that opens meanwhile. One that a
    close already waits for is left to that close. The end of its input, with no `stop`
    before it, is how the child tells that from the person ending the session."""
    global prepared
    prepared = None
    leave()


@runs(OpenSession, rail="general")
def open_session(effect: OpenSession, emit: Emit, /) -> None:
    leave("stop")
    given = prepared
    if given is None or not given[1]():
        emit(SessionEnded(effect, "off"))
        return
    try:
        session_child = SessionChild(effect, emit)
    except OSError:
        emit(SessionEnded(effect, "crashed"))
        raise
    asked = {"invite": effect.invite, "voice": effect.voice}
    session_child.unsent.put(json.dumps({**given[0]._asdict(), **asked}))
    session_children.append(session_child)
    if prepared is None:
        leave()


@runs(CloseSession, rail="general")
def close_session(_effect: CloseSession, _emit: Emit, /) -> None:
    leave("stop")


@runs(SetSessionVoice, rail="general")
def set_session_voice(effect: SetSessionVoice, _emit: Emit, /) -> None:
    for session_child in session_children:
        session_child.unsent.put("voice on" if effect.on else "voice off")
