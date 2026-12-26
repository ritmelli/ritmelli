import asyncio

import pytest

from ritmelli.ports.session.child_process_test import Started
from ritmelli.ports.session.child_test import SKIP, asked_of, until
from ritmelli.ports.session.local_app_test import by_token, planted
from ritmelli.ports.session.relay_test import AUDIO, LATER, LINK, MUTED, Relay
from ritmelli.ports.session.voice_test import PART, PCM
from ritmelli.transports.http_local_test import Client, served

OPEN = MUTED | {"on": True}
WITH_A_MIC = """
from ritmelli.ports.session.voice_test import Ring
made = child.Voice
child.Voice = lambda _, *others: made(Ring, *others)
"""


@pytest.mark.timeout(20)
def test_the_voice_goes_out_on_one_link_and_its_end_leaves_the_session(
    request: pytest.FixtureRequest,
) -> None:
    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            started = Started(asked_of(client, relay), WITH_A_MIC, voice=True)

            def asked(path: str) -> int:
                return [each.path for each in relay.requests].count(path)

            async def muted_and_back(links: int) -> None:
                await until(lambda: asked(AUDIO) == links)
                relay.frames.clear()
                for message in (MUTED, MUTED | LATER, OPEN):
                    await relay.open[-1][0].send_json(message)
                heard = list[bytes]()
                while PART not in heard or heard[-1] != PCM:
                    await asyncio.sleep(0.01)
                    heard = [f[:4] for f in relay.frames if f[:4] in (PART, PCM)]
                assert (heard.count(PART), asked(AUDIO)) == (1, links)
                await until(lambda: "voice open" in started.said[-3:])

            await muted_and_back(1)
            assert relay.audio
            relay.sees_drops, audio = False, relay.audio[0]
            relay.open[-1][1].abort()
            await until(lambda: audio.closed)
            assert asked(LINK) == 1
            await muted_and_back(2)
            for turn, why in ("off", "closed"), ("on", "open"):
                started.said.clear()
                started.child.send(f"voice {turn}")
                await started.until_said(f"voice {why}")
            await muted_and_back(3)
            await relay.audio[0].close(code=4400)
            await started.until_said("voice closed")
            started.child.send("voice off")
            started.child.send("voice on")
            await relay.open[-1][0].send_json(SKIP)
            await until(lambda: "reply" in {each["type"] for each in relay.messages})
            await asyncio.sleep(0.1)
            assert asked(AUDIO) == 3
            started.child.close()
            lines = ["voice open", "voice closed", "ended host_left"]
            assert await started.ended() == (0, lines, [])

    served(planted(request), by_token, talk)
