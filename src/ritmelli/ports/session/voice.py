"""Decides when the microphone goes to a session, and says why when it does not."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol

from ritmelli.audio.raw_voice.gate import Blocked, RawBlock
from ritmelli.kernel import Constant
from ritmelli.ports.session.relink import Clock, Waits

LOOK_S = Constant(
    0.02,
    "s",
    why="How soon an audio link opens once it may, and the voice that is back is said."
    " It is not felt next to the time that the link itself takes.",
)
LASTED_S = Constant(
    1.0,
    "s",
    why="A stop up to this long, such as the start of an audio link, is over before"
    " the person can act on its reason.",
)

After = Literal["again", "next_link", "never"]


class RawVoice(Protocol):
    @property
    def blocked(self) -> Blocked | None: ...
    def allow(self, on: bool) -> None: ...
    def take(self) -> tuple[RawBlock, ...]: ...
    def close(self) -> None: ...


class Microphone(Protocol):
    def owe_part(self) -> None: ...
    def part(self) -> bytes: ...
    def due(self) -> bytes: ...


class Voice:
    """The audio link is up while the text link lives and the person has the voice on. A
    mute shuts only the voice gate: the server counts the links that a session opens."""

    def __init__(
        self,
        open_mic: Callable[[], RawVoice | None],
        microphone: Callable[[RawVoice, Callable[[], float]], Microphone],
        link: Callable[[str, Microphone, Callable[[], None]], Awaitable[After]],
        say: Callable[[str], None],
        clock: Clock,
    ) -> None:
        self._open_mic = open_mic
        self._new_microphone = microphone
        self._link = link
        self._say = say
        self._clock = clock
        self._waits = Waits(clock)
        self._asked = asyncio.Event()
        self._over = False
        self._mic: RawVoice | None = None
        self._resume: str | None = None
        self._call: bool | None = None
        self._tries: asyncio.Task[None] | None = None
        self._microphone: Microphone | None = None
        self._heard: RawVoice | None = None

    def linked(self, resume: str) -> None:
        """A text link is up. Its audio link waits for the first `mic` of the server,
        which may refuse the resume before it."""
        self._resume = resume

    def dropped(self) -> None:
        """The text link is down. The next one starts with the voice gate shut."""
        self._call = None
        if self._mic is not None:
            self._mic.allow(False)
        self._hang_up()

    def mic(self, on: bool) -> None:
        """The server drops what it hears after each mute of the call until the receipt
        of that mute, also when the voice was already shut or its link still opens."""
        self._call = on
        if self._mic is not None:
            self._mic.allow(on)
        if not on and self._microphone is not None:
            self._microphone.owe_part()

    def turn(self, on: bool) -> None:
        """The person turns the voice on or off. Off, nothing reads the microphone."""
        if not on:
            self._shut()
            self._hang_up()
        elif self._mic is None and not self._over:
            self._asked.set()
            self._mic = self._open_mic()
            if self._mic is not None:
                self._mic.allow(self._call is True)

    async def run(self) -> None:
        """Goes on for the whole session, until it is cancelled. Once the person turned
        the voice on, says `voice open` at once, and a reason only when it lasted."""
        said = ""
        try:
            await self._asked.wait()
            async with asyncio.TaskGroup() as group:
                while True:
                    why, since = self._why(), self._clock.now()
                    while why == self._why():
                        lasted = self._clock.now() - since > LASTED_S
                        if why != said and (why == "open" or lasted):
                            said = why
                            self._say(f"voice {why}")
                        self._dial(group)
                        await self._clock.sleep(LOOK_S)
        finally:
            self._shut()

    def _why(self) -> str:
        return "closed" if self._heard is None else self._heard.blocked or "open"

    def _shut(self) -> None:
        if self._mic is not None:
            self._mic.close()
        self._mic = None

    def _hang_up(self) -> None:
        """Cancels once: a second cancel would cut the last message of the link."""
        self._heard = None
        if self._tries is not None and not self._tries.cancelling():
            self._tries.cancel()

    def _dial(self, group: asyncio.TaskGroup) -> None:
        if self._tries is not None and not self._tries.done():
            return
        if self._resume is None or self._call is None or self._mic is None:
            return
        self._tries = group.create_task(self._try(self._resume, self._mic))

    async def _try(self, resume: str, mic: RawVoice) -> None:
        """Goes on while the text link lives. A refused resume waits for the next one,
        and after a link the server closed for good, nothing reads the microphone."""

        def opened() -> None:
            self._waits.up()
            self._heard = mic

        while True:
            self._microphone = self._new_microphone(mic, self._clock.now)
            try:
                after = await self._link(resume, self._microphone, opened)
            finally:
                self._heard = None
                wait = self._waits.after_drop()
            if after != "again":
                break
            await self._clock.sleep(wait)
        self._resume = None
        if after == "never":
            self._over = True
            self._shut()
