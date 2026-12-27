import contextlib
import sys
import threading
from queue import SimpleQueue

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


def log_unknown(_line: str) -> None:
    """Without the text of the line, which can hold the invite or the token."""
    print("session: unknown line", file=sys.stderr)


class SessionChild:
    """The process of one session. A constructor that raises leaves it killed, with its
    input closed, and gives no end of the session: that is for the caller to tell."""

    def __init__(self, effect: OpenSession, emit: Emit) -> None:
        self.effect = effect
        self.emit = emit
        self.over = False
        self.emitting = threading.Lock()
        self.begun = threading.Event()
        self.unsent = SimpleQueue[str | None]()
        self.child = open_child(app_argv("--session"), self.heard, log_unknown, None)
        try:
            self.child.follow(threading.Thread(target=self.write, daemon=True))
        except Exception:
            self.leave()
            raise
        finally:
            self.begun.set()

    def heard(self, line: str | None) -> None:
        """An end waits for the constructor: none goes out of one that raises."""
        if line is None:
            self.unsent.put(None)
            line = "ended crashed"
        event = ChildLine.event_of(self.effect, line)
        if event is None:
            log_unknown(line)
            return
        if isinstance(event, SessionEnded):
            self.begun.wait()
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

    def leave(self, *orders: str) -> bool:
        """Whether the child is known to have ended: one that outlives the kill is still
        on. Each call waits and answers by itself, also beside one of another thread."""
        with self.emitting:
            self.over = True
        for order in (*orders, None):
            self.unsent.put(order)
        if self.child.wait(SESSION_STOP_S) is None:
            self.child.kill("late")
        return self.child.wait(SESSION_STOP_S) is not None


@runs(OpenSession, rail="general")
def open_session(effect: OpenSession, emit: Emit, /) -> None:
    emit(SessionEnded(effect, "off"))


@runs(CloseSession, rail="general")
def close_session(_effect: CloseSession, _emit: Emit, /) -> None:
    pass


@runs(SetSessionVoice, rail="general")
def set_session_voice(_effect: SetSessionVoice, _emit: Emit, /) -> None:
    pass
