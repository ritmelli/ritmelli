"""Decides when the microphone goes to a session, and says why when it does not."""

import asyncio
from collections.abc import Awaitable, Callable

from ritmelli.kernel import Constant
from ritmelli.ports.session.audio_link import After
from ritmelli.ports.session.microphone import Microphone, RawVoice
from ritmelli.ports.session.relink import Clock, Waits

LOOK_S = Constant(
    0.02, "s", why="How soon the voice that is back is said. No one feels this much."
)
LASTED_S = Constant(
    1.0, "s", why="A shorter stop, as a link that starts, is over before anyone acts."
)


class Voice:
    """The audio link is up only while the text link is up and the voice is on. A
    mute shuts only the voice gate: the server counts the links that a session opens."""

    def __init__(
        self,
        open_mic: Callable[[], RawVoice | None],
        link: Callable[[str, Microphone, Callable[[], None]], Awaitable[After]],
        say: Callable[[str], None],
        clock: Clock,
    ) -> None:
        self._open_mic = open_mic
        self._link = link
        self._say = say
        self._clock = clock
        self._waits = Waits(clock)
        self._told, self._asked, self._up = (asyncio.Event() for _ in range(3))
        self._over = False
        self._mic: RawVoice | None = None
        self._resume: str | None = None
        self._call: bool | None = None
        self._tries: asyncio.Task[None] | None = None
        self._microphone: Microphone | None = None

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
        self._told.set()
        if self._mic is not None:
            self._mic.allow(on)
        if not on and self._microphone is not None:
            self._microphone.owe_part()

    def turn(self, on: bool) -> None:
        """The person turns the voice on or off, and `run` turns it off at its end. Off
        closes the microphone, and no more sound leaves."""
        if on and self._mic is None and not self._over:
            self._asked.set()
            self._mic = self._open_mic()
            if self._mic is not None:
                self._mic.allow(self._call is True)
                self._told.set()
        elif not on:
            if self._mic is not None:
                self._mic.close()
            self._mic = None
            self._hang_up()

    async def run(self) -> None:
        """Raises the error itself: a report reads no line of one inside a group."""
        try:
            await self._run()
        except ExceptionGroup as errors:
            raise errors.exceptions[0] from None

    async def _run(self) -> None:
        """Cancelled, it waits for the link to hang up and leaves the voice off."""
        async with asyncio.TaskGroup() as group:
            group.create_task(self._tell())
            try:
                while not self._over:
                    self._told.clear()
                    if self._resume and self._call is not None and self._mic:
                        opens = self._try(self._resume, self._mic)
                        self._tries = group.create_task(opens)
                        await asyncio.wait([self._tries])
                    else:
                        await self._told.wait()
            finally:
                self.turn(False)
                if self._tries is not None:
                    await asyncio.wait([self._tries])
                self.turn(False)

    async def _tell(self) -> None:
        """Once the person turned the voice on, says `voice open` at once, and a reason
        only when it lasted. After `closed`, nothing looks until a link is up."""
        await self._asked.wait()
        said, why, since = "", "closed", self._clock.now()
        while True:
            if why != self._why():
                why, since = self._why(), self._clock.now()
            lasted = self._clock.now() - since > LASTED_S
            if why != said and (why == "open" or lasted):
                said = why
                self._say(f"voice {why}")
            if said == "closed":
                await self._up.wait()
            await self._clock.sleep(LOOK_S)

    def _why(self) -> str:
        mic = self._mic if self._up.is_set() else None
        return "closed" if mic is None else mic.blocked or "open"

    def _hang_up(self) -> None:
        """Cancels once: a second cancel would cut the last message of the link."""
        self._up.clear()
        if self._tries is not None and not self._tries.cancelling():
            self._tries.cancel()

    async def _try(self, resume: str, mic: RawVoice) -> None:
        """A refused resume waits for the next text link. After a `never`, none opens. A
        link that is cancelled answers nothing: the voice back on opens another one."""

        def opened() -> None:
            self._waits.up()
            self._up.set()

        while True:
            self._microphone = Microphone(mic, self._clock.now)
            try:
                after = await self._link(resume, self._microphone, opened)
            finally:
                self._up.clear()
                wait = self._waits.after_drop()
            if after != "again":
                break
            await self._clock.sleep(wait)
        self._resume = None
        self._over = after == "never"
