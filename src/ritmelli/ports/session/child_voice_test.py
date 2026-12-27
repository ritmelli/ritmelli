import asyncio

import pytest

from ritmelli.ports.session import relay_test
from ritmelli.ports.session.child_process_test import Started, until
from ritmelli.ports.session.child_test import SKIP
from ritmelli.ports.session.local_app_test import by_token, planted
from ritmelli.ports.session.relay_test import AUDIO, LATER, LINK, MUTED, Relay
from ritmelli.ports.session.voice_test import tags
from ritmelli.transports.http_local_test import Client, served

pytestmark = pytest.mark.timeout(20)
OPEN = relay_test.FROM_SERVER["the microphone is open in the call"]
WITH_A_MIC = """
from ritmelli.ports.session.voice_test import Raw
child.Voice = lambda _, *others, made=child.Voice: made(Raw, *others)
"""


def test_the_voice_goes_out_on_one_link_and_its_end_leaves_the_session(
    request: pytest.FixtureRequest,
) -> None:
    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            started = Started(client.port, relay, WITH_A_MIC)

            def asked(path: str) -> int:
                return [each.path for each in relay.requests].count(path)

            async def muted_and_back(links: int) -> None:
                await until(lambda: asked(AUDIO) == links)
                relay.frames.clear()
                for message in (MUTED, MUTED | LATER, OPEN):
                    await relay.open[-1][0].send_json(message)
                heard = list[bytes]()
                while b"PART" not in heard or heard[-1] != b"PCM ":
                    await asyncio.sleep(0.01)
                    heard = tags(relay.frames)
                assert (heard.count(b"PART"), asked(AUDIO)) == (1, links)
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
                await until(lambda line=f"voice {why}": line in started.said)
            await muted_and_back(3)
            await relay.audio[0].close(code=4400)
            await until(lambda: "voice closed" in started.said)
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


def test_a_stop_ends_a_link_as_the_other_hangs(request: pytest.FixtureRequest) -> None:
    hangs = "from ritmelli.ports.session import audio_link, link\n"
    hangs += "audio_link.CLOSE_S = link.CLOSE_S = 60"

    async def last_heard(client: Client, holds_voice: bool) -> object:
        async with (relay := Relay()):
            started = Started(client.port, relay, WITH_A_MIC + hangs)
            await until(lambda: relay.audio)
            assert relay.audio
            await relay.open[-1][0].send_json(OPEN)
            await until(lambda: b"PCM " in tags(relay.frames))
            _, held = relay.audio if holds_voice else relay.open[-1]
            held.pause_reading()
            started.child.send("stop")
            assert (await started.ended())[0] == 0
            heard = relay.messages[-1]["type"], tags(relay.frames)[-1]
            held.resume_reading()
            return heard[not holds_voice]

    async def talk(client: Client) -> None:
        heard = last_heard(client, True), last_heard(client, False)
        assert await asyncio.gather(*heard) == ["end", b"PART"]

    served(planted(request), by_token, talk)
