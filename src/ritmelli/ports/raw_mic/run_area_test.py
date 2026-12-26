from typing import Any
from unittest import mock

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.gate import Gate
from ritmelli.audio.raw_voice.gate_test import DISCARD, FIRST, HOLD, LOOK_S, NOTHING
from ritmelli.audio.ring import Layout, RawLook, Ring
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.raw_mic.run import AreaOrRing, OpenedArea
from ritmelli.ports.raw_mic.tuning import AREA_WAIT_S
from ritmelli.ports.shared_memory.filter_ring_test import Filter

BLOCK = 480
WAIT_OVER = int(AREA_WAIT_S / LOOK_S) + 1
NEVER = 999


class Mic(Filter):
    """A filter that writes the voice to the ring and, under a permission, its negative
    to the area. One copy owns both, and its slot in the ring is of another microphone,
    so both readers show the same source."""

    def __init__(self, text: str) -> None:
        layout = Layout.parse(text)
        memory = np.zeros(layout.size, np.uint8)
        super().__init__(layout, memory)
        self.record["leitor"][0]["ep"][0] = 5
        self.record["voz_dono"] = self.owner = self.copy = 9
        self.now, self.beat, self.fails = 0.0, -1000, False
        self.unread = list[tuple[int, NDArray[np.float32]]]()
        self.there, self.stopped_ms, self.kept = True, 500, 0
        self.ring = Ring(memory, layout, self.ms)
        self.seen = self.given = self.ring.raw_voice()
        self.gate, self.out, self.calls = Gate(), list[int](), mock.Mock()
        self.calls.open.side_effect = self.opens
        self.voice = AreaOrRing(
            ring=self.of_ring,
            close_ring=self.calls.close_ring,
            open_area=self.calls.open,
            now=lambda: self.now,
        )

    def ms(self) -> int:
        return int(self.now * 1000)

    def opens(self) -> OpenedArea | None:
        self.unread.clear()
        if not self.there:
            return None
        return OpenedArea(
            look=self.of_area,
            stopped_ms=self.stopped_ms,
            close=self.calls.close_area,
        )

    def permit(self, permission: int) -> None:
        self.ring.session_voice(permission)
        self.owner = self.owner if permission else 0

    def step(self, *, to_area: bool = True) -> None:
        self.now += LOOK_S
        start, ms, permission = self.written(), self.ms(), self.ring.voice_permission()
        self.say(BLOCK, ms)
        self.record["batida_app"] = self.record["voz_batida"] = ms
        if to_area and permission:
            said = -np.arange(start, start + BLOCK, dtype=np.float32)
            self.unread.append((permission, said))
            self.owner, self.beat = self.copy, ms

    def of_ring(self) -> RawLook:
        self.seen = self.ring.raw_voice()
        return self.seen

    def of_area(self) -> RawLook:
        """The blocks of the permission of now, or only the newest `kept` of them once
        more than half of the area went by unread. Its age is the one of the newest
        block of any. Its rate and the age of the app are off by the owner, so neither
        the look of the ring nor a constant passes for them."""
        if self.fails:
            raise OSError("a broken area")
        unread, self.unread = self.unread, []
        whole = len(unread) * BLOCK <= 16384
        now = [pcm for permission, pcm in unread if permission == self.seen.permission]
        self.given = self.seen._replace(
            app_ms=self.seen.app_ms + self.owner,
            voice_ms=self.ms() - self.beat,
            source=(self.owner,),
            stranger=False,
            whole=whole,
            rate=self.seen.rate - self.owner,
            pcm=np.concatenate((NOTHING, *now[0 if whole else len(now) - self.kept :])),
        )
        return self.given

    def look(self) -> str:
        """Who answers: r for the look of the ring as it came, a for the one of the area
        with its source marked. `out` gets the first frame of each block that leaves."""
        look = self.voice.raw_voice()
        self.out += [int(b.pcm[0]) for b in self.gate.take(self.now, look, None)]
        if look is self.seen:
            return "r"
        assert look.source[0] < 0
        assert look == self.given._replace(source=(look.source[0], self.owner))
        return "a"

    def run(self, looks: int, first: int = 0) -> str:
        """The area gets no block before the look `first`."""
        who = ""
        for turn in range(looks):
            self.step(to_area=turn >= first)
            who += self.look()
        return who

    def due(self, began: int) -> list[int]:
        """What has left by now of a voice whose source began on the block at `began`:
        all of it past the discard, up to what the gate still holds."""
        end = self.written() - HOLD * BLOCK
        return [*range(began + (DISCARD + 1) * BLOCK, end, BLOCK)]


def test_an_area_that_does_not_serve_leaves_each_look_to_the_ring(
    text: str, recorded: list[dict[str, Any]]
) -> None:
    absent, late, silent, broken = (Mic(text) for _ in range(4))
    absent.there = late.there = False
    for permission in (0, 1, 2, 0, 3):
        absent.permit(permission)
        late.permit(permission)
        assert absent.run(20) + late.run(20) == "r" * 40
    absent.voice.close()
    assert absent.calls.mock_calls == [mock.call.open()] * 4 + [mock.call.close_ring()]
    late.there = True
    assert late.run(20) == "r" * 20
    late.permit(4)
    assert late.run(20) == "r" + "a" * 19

    silent.stopped_ms = 125
    silent.permit(8)
    assert silent.run(20) + silent.run(20, NEVER) == "r" + "a" * 35 + "r" * 4
    silent.permit(9)
    assert silent.run(20) == "a" * 20
    silent.permit(10)
    assert silent.run(20, NEVER) + silent.run(20) == "r" * 40
    for past, answer in ((0.0, "a"), (0.001, "r")):
        edge = Mic(text)
        edge.permit(7)
        assert edge.look() == "r"
        edge.now = AREA_WAIT_S + past
        assert edge.look() + edge.run(1) == "r" + answer

    broken.calls.open.side_effect = [Exception("any fault"), broken.opens()]
    broken.permit(7)
    assert broken.run(20) == "r" * 20
    broken.permit(8)
    assert broken.run(20) == "a" * 20
    broken.fails = True
    assert broken.run(1) == "r"
    broken.fails = False
    assert broken.run(20) == "r" * 20
    broken.permit(9)
    assert broken.run(20) == "a" * 20
    assert [each["where"] for each in recorded] == ["look", "look"]


def test_the_area_answers_from_a_block_in_the_wait_until_it_stops(text: str) -> None:
    mic = Mic(text)
    mic.permit(7)
    began = mic.written() + WAIT_OVER * BLOCK
    assert mic.run(110, WAIT_OVER) == "r" * WAIT_OVER + "a" * (110 - WAIT_OVER)
    assert mic.out == [-at for at in mic.due(began)] != []
    for _ in range(90):
        mic.step()
    assert mic.run(9) == "a" * 9
    mic.copy = 4
    assert mic.run(9) == "a" * 9
    assert mic.run(64, NEVER) == "a" * 64
    mic.out.clear()
    began = mic.written()
    mic.step(to_area=False)
    mic.beat = mic.ms() - 501
    assert mic.look() == "r"
    assert mic.run(2 * FIRST) == "r" * 2 * FIRST
    assert mic.out == mic.due(began) != []

    mic.permit(3_000_000_000)
    assert mic.run(1, NEVER) == "r"
    for _ in range(90):
        mic.step()
    assert mic.run(9) == "r" + "a" * 8
    mic.permit(1)
    mic.kept = 1
    for _ in range(90):
        mic.step()
    assert mic.run(9) == "a" * 9
    for permission, unread, kept in ((2, 1, 0), (3, 90, 0), (4, 90, 1)):
        mic.kept = kept
        for _ in range(unread):
            mic.step()
        mic.now += 65 * LOOK_S
        assert mic.look() == "r"
        mic.permit(permission)
        assert mic.run(9) == "a" * 9
    mic.voice.close()
    assert mic.calls.mock_calls == [
        mock.call.open(),
        mock.call.close_area(),
        mock.call.close_ring(),
    ]


def test_the_voice_comes_back_by_the_area_after_each_mute_of_a_second(
    text: str,
) -> None:
    mic, always = Mic(text), 1_000_000
    without_a_microphone = mic.record["leitor"][0][1:2]
    without_a_microphone["dono"], without_a_microphone["batida"] = 6, always
    for turn in range(20):
        first = (turn + 1) % (WAIT_OVER + 1)
        mic.permit(0)
        mic.out.clear()
        assert mic.run(128) == "r" * 128
        mic.permit(turn + 1)
        mic.copy = 9 + turn % 3
        began = mic.written() + first * BLOCK
        assert mic.run(first + FIRST + 9, first) == "r" * first + "a" * (FIRST + 9)
        assert mic.out == [-at for at in mic.due(began)] != []
