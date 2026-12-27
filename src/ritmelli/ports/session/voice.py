"""Decides when the microphone goes to a session."""

import asyncio
from collections.abc import Awaitable, Callable

from ritmelli.ports.session.audio_link import After
from ritmelli.ports.session.microphone import Microphone, RawVoice


class Voice:
    """The audio link is up while the text link lives and the person has the voice on. A
    mute shuts only the voice gate: the server counts the links that a session opens."""

    def __init__(
        self,
        open_mic: Callable[[], RawVoice | None],
        link: Callable[[str, Microphone, Callable[[], None]], Awaitable[After]],
        now: Callable[[], float],
    ) -> None:
        self._open_mic = open_mic
        self._link = link
        self._now = now
        self._told = asyncio.Event()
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
        if on and self._mic is None:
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
        """Cancelled, it waits for the link to hang up and leaves the voice off."""
        async with asyncio.TaskGroup() as group:
            try:
                while True:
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

    def _hang_up(self) -> None:
        """Cancels once: a second cancel would cut the last message of the link."""
        if self._tries is not None and not self._tries.cancelling():
            self._tries.cancel()

    async def _try(self, resume: str, mic: RawVoice) -> None:
        """Whatever the audio link answers, the next one waits for the next text link. A
        link that is cancelled answers nothing: the voice back on opens another one."""
        self._microphone = Microphone(mic, self._now)
        await self._link(resume, self._microphone, lambda: None)
        self._resume = None
