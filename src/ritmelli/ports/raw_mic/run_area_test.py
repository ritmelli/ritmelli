import json
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.area_test import Bench
from ritmelli.audio.raw_voice.gate import Gate
from ritmelli.audio.raw_voice.gate_test import DISCARD, FIRST, HOLD, LOOK_S, NOTHING
from ritmelli.audio.ring import Layout, RawLook, Ring
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.raw_mic import run, windows_mute
from ritmelli.ports.raw_mic.run import FROM_AREA, AreaOrRing, OpenedArea
from ritmelli.ports.raw_mic.run_test import Pc
from ritmelli.ports.raw_mic.tuning import AREA_WAIT_S
from ritmelli.ports.shared_memory import filter_ring
from ritmelli.ports.shared_memory.filter_ring_test import Filter

BLOCK = 480
WAIT_OVER = int(AREA_WAIT_S / LOOK_S) + 1
NEVER = 999
ONE_AREA = [mock.call.open(), mock.call.close_area(), mock.call.close_ring()]
OF_AREA = 1 << 23


class Mic(Filter):
    """A filter that writes the voice to the ring and, under a permission, its negative
    to the area. Until `copy` changes, one copy writes both, and its slot in the ring is
    of another microphone, so a block of the area comes with the source of the ring.
    In `between`, the permission and the target that the app writes after a look at the
    ring and before the one at the area, a pair for each look."""

    def __init__(self, text: str, own: bool) -> None:
        layout = Layout.parse(text)
        memory = np.zeros(layout.size, np.uint8)
        super().__init__(layout, memory)
        self.record["leitor"][0]["ep"][0] = 5
        self.record["voz_dono"] = self.owner = self.copy = 9
        self.now, self.beat, self.fails = 0.0, -1000, False
        self.unread = list[tuple[int, NDArray[np.float32]]]()
        self.there, self.stopped_ms, self.kept, self.own = True, 500, 0, own
        self.between = list[tuple[int, int]]()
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
        block of any. Its rate and the age of the app are the ones that the ring has.
        With `own` they are off by the owner, so neither the look of the ring nor a
        constant passes for them."""
        if self.fails:
            raise OSError("a broken area")
        if self.between:
            permission, target = self.between.pop(0)
            self.permit(permission)
            self.ring.target(target)
            self.of_ring()
        unread, self.unread = self.unread, []
        whole = len(unread) * BLOCK <= 16384
        now = [pcm for permission, pcm in unread if permission == self.seen.permission]
        self.given = self.seen._replace(
            app_ms=self.seen.app_ms + self.own * self.owner,
            voice_ms=self.ms() - self.beat,
            source=(self.owner,),
            stranger=False,
            whole=whole,
            rate=self.seen.rate - self.own * self.owner,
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
        assert look.source[0] == FROM_AREA < 0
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


def a_stop_or_a_wait_that_ends(silent: Mic, late: Mic, text: str, own: bool) -> None:
    silent.stopped_ms = 125
    silent.permit(8)
    assert silent.run(20) + silent.run(20, NEVER) == "r" + "a" * 35 + "r" * 4
    silent.now += 3600
    assert silent.run(9) == "r" * 9
    silent.permit(9)
    assert silent.run(20) == "a" * 20
    silent.permit(10)
    assert silent.run(20, NEVER) + silent.run(20) == "r" * 40
    silent.permit(11)
    silent.step()
    silent.now += 65 * LOOK_S
    assert silent.look() == "r"
    silent.voice.close()
    assert silent.calls.mock_calls == ONE_AREA
    assert late.run(1) == "a"
    late.between = [(4, 8), (0, 8)]
    assert late.run(9, 1) == "aa" + "r" * 7
    for began in (0.0, LOOK_S):
        for past, answer in ((0.0, "a"), (0.001, "r"), (np.spacing(AREA_WAIT_S), "r")):
            edge = Mic(text, own)
            edge.now = began
            edge.permit(7)
            assert edge.look() == "r"
            edge.now = began + AREA_WAIT_S + past
            assert edge.look() + edge.run(1) == "r" + answer


def test_an_area_that_does_not_serve_leaves_each_look_to_the_ring(
    text: str, recorded: list[dict[str, Any]]
) -> None:
    for own, error in ((True, Exception("any fault")), (False, OSError("no area"))):
        absent, late, silent, broken = (Mic(text, own) for _ in range(4))
        absent.there = late.there = False
        for permission in (0, 1, 2, 0, 3):
            absent.permit(permission)
            late.permit(permission)
            assert absent.run(20) + late.run(20) == "r" * 40
        absent.voice.close()
        assert absent.calls.mock_calls == [mock.call.open()] * 4 + [
            mock.call.close_ring()
        ]
        late.there = True
        assert late.run(20) == "r" * 20
        late.now += 3600
        assert late.run(9) == "r" * 9
        late.permit(4)
        assert late.run(20) == "r" + "a" * 19
        a_stop_or_a_wait_that_ends(silent, late, text, own)

        broken.calls.open.side_effect = [error, broken.opens()]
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
        broken.now += 3600
        assert broken.run(9) + broken.run(65, NEVER) == "a" * 73 + "r"

        again = Mic(text, own)
        again.calls.open.side_effect = [error, error, again.opens()]
        for permission, answer in ((7, "r"), (0, "r"), (8, "r"), (9, "r"), (100, "a")):
            again.permit(permission)
            again.fails = permission in (8, 9)
            assert again.run(9) == answer * 9
    assert [each["where"] for each in recorded] == ["look"] * 3
    assert [each["opens"] for each in recorded] == [True] * 3


def test_the_area_answers_from_a_block_in_the_wait_until_it_stops(text: str) -> None:
    for own in (True, False):
        mic = Mic(text, own)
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


def test_each_new_permission_tries_the_area_for_its_whole_wait(
    text: str, recorded: list[dict[str, Any]]
) -> None:
    for own in (True, False):
        mic, always = Mic(text, own), 1_000_000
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

        for before, permission, first, answer in (
            (0, 0xFFFF0000, WAIT_OVER, "a"),
            (0xFFFF0001, 0xFFFF0002, WAIT_OVER + 1, "r"),
            (0xFFFF0003, 0xFFFF0004, WAIT_OVER, "a"),
            (0, 0xFFFF0005, WAIT_OVER + 1, "r"),
        ):
            mic.permit(before)
            assert mic.run(5, NEVER) == "r" * 5
            mic.permit(permission)
            assert mic.run(first + 9, first) == "r" * first + answer * 9
        mic.permit(3)
        assert mic.run(1, NEVER) == "r"
        for _ in range(90):
            mic.step()
        assert mic.run(9, 2) == "r" * 9
        mic.permit(4)
        mic.step(to_area=False)
        mic.unread.append((4, np.zeros(160, np.float32)))
        mic.beat = mic.ms()
        assert mic.look() == "a"
        mic.fails = True
        mic.permit(5)
        assert mic.run(1) == "r"
        assert [each["where"] for each in recorded] == ["look"]
        mic.fails = False
        assert mic.run(9) == "r" * 9
        mic.permit(6)
        assert mic.run(9, 1) == "r" + "a" * 8
        mic.voice.close()
        assert mic.calls.mock_calls == ONE_AREA


class Served(Pc):
    """The filter of Pc also writes to the real area, its frames counted from OF_AREA.
    With `writes` off it only beats. With no permission it frees the place."""

    def __init__(self, of_ring: str, of_area: str) -> None:
        super().__init__(Layout.parse(of_ring))
        self.of_area = of_area
        self.bench, self.copy, self.writes = Bench(of_ring, of_area), 3, True
        self.bench.frame = OF_AREA
        self.map = mock.Mock(memory=self.bench.memory)
        self.trusted = mock.Mock(return_value=self.map)

    def start(self, mic: run.RawMic) -> None:
        self.mic = mic
        self.run(0.1)
        self.mic.allow(True)

    def say(self, frames: int, ms: int) -> None:
        super().say(frames, ms)
        self.bench.now, permission = ms, int(self.record["pista_reservado"][0])
        if permission and self.writes:
            self.said[self.bench.frame] = self.now
            microphone = int(self.record["alvo"][0]), int(self.record["voz_taxa"][0])
            self.bench.write(frames, permission, *microphone)
        self.bench.put("owner", "<I", self.copy if permission else 0)
        self.bench.put("owner_beat", "<q", ms)

    def comes(self) -> tuple[str, int, float]:
        """Who gives the voice that leaves in the next second, its generation, and the
        look past the discard its first frame was said at: 2 if the first look opens."""
        began = self.now
        self.run(1)
        generation, frames = self.voice()
        who = "area" if frames[0] >= OF_AREA else "ring"
        return who, generation, (self.said[int(frames[0])] - began) / LOOK_S - DISCARD


@pytest.fixture
def served(
    text: str, pytestconfig: pytest.Config, monkeypatch: pytest.MonkeyPatch
) -> Served:
    abi = pytestconfig.rootpath / "filter/abi"
    made = Served(text, (abi / "raw_voice.layout.json").read_text("utf-8"))
    ring = mock.Mock(memory=made.record.view(np.uint8), close=made.closes)
    opens = "ritmelli.ports.shared_memory.run.open_existing"
    monkeypatch.setattr(opens, mock.Mock(return_value=ring))
    for where in (run, windows_mute):
        monkeypatch.setattr(where, "perf_counter", lambda: made.now + 4096)
        monkeypatch.setattr(where, "Thread", mock.Mock())
    for where in (run, filter_ring):
        monkeypatch.setattr(where, "tick_ms", made.ms)
    monkeypatch.setattr(run, "trusted", made.trusted)
    monkeypatch.setattr(run, "WindowsMute", mock.Mock(return_value=made.windows))
    made.start(run.RawMic.open(abi, made.mute_of))
    return made


def test_an_area_the_app_cannot_read_or_trust_leaves_the_voice_to_the_ring(
    served: Served, text: str, tmp_path: Path, recorded: list[dict[str, Any]]
) -> None:
    file = tmp_path / "raw_voice.layout.json"
    (tmp_path / "ring.layout.json").write_text(text, "utf-8")
    served.trusted.reset_mock()
    served.trusted.return_value = None
    for old, new in (
        (None, ""),
        (served.of_area, "[]"),
        ('"offset": 133144', '"offset": 133140'),
        ("RAW_VOICE_BLOCKS", "BLOCKS"),
        ("RitmelliRawVoice1", "Another\u00e9"),
    ):
        if old is not None:
            file.write_text(served.of_area.replace(old, new), "utf-8")
        mic = run.RawMic.open(tmp_path, served.mute_of)
        file.unlink(missing_ok=True)
        served.start(mic)
        assert served.comes() == ("ring", 1, 2)
    served.trusted.return_value = served.map
    served.record["pista_reservado"], served.bench.memory[4] = 8, 2
    assert served.comes() == ("ring", 2, 2)
    served.record["pista_reservado"], served.bench.memory[4] = 9, 1
    assert served.comes() == ("area", 4, 3)
    assert served.trusted.call_args_list == [mock.call(r"Global\Anotheré", 133152)] * 3
    told = [(each["where"], each["fault"]["type"], each["opens"]) for each in recorded]
    kinds = "FileNotFoundError", "TypeError", "ValueError", "KeyError"
    of_area = "look", "ValueError", True
    assert told == [*(("load", kind, True) for kind in kinds), of_area]
    served.mic.close()
    assert (served.map.close.call_count, served.closes.call_count) == (2, 1)


def test_a_call_that_mutes_between_two_looks_starts_the_voice_over_by_each_reader(
    served: Served,
) -> None:
    generation = served.waiting()
    for permission, who, first in ((7, "area", 1), (8, "ring", 0), (9, "area", 1)):
        served.record["pista_reservado"], served.writes = permission, permission == 9
        for on in (False, True, False, True):
            served.mic.allow(on)
        assert served.left() == ("call_mute", 0)
        served.run(LOOK_S)
        assert served.left() == ("call_mute", 0)
        served.writes = False
        served.run(2 * LOOK_S)
        served.writes = who == "area"
        assert served.comes() == (who, generation + 1, first)
        generation, served.writes = served.waiting(), True
        served.run(LOOK_S, takes=False)
    assert served.trusted.call_count == 1


def test_a_live_beat_with_no_block_loses_the_voice_and_a_long_mute_does_not(
    served: Served, text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    beat_ms = json.loads(served.of_area)["constants"]["RAW_VOICE_BEAT_MS"]
    assert served.comes() == ("area", 1, 2)
    served.writes, stops = False, served.now + beat_ms / 1000
    served.run(beat_ms // (1000 * LOOK_S) * LOOK_S)
    assert (served.mic.blocked, served.voice()[0]) == ("no_filter", 1)
    served.now = stops + 1 / 1024 - LOOK_S
    assert served.comes() == ("ring", 2, 2)
    served.writes = True
    assert served.comes() == ("ring", 2, 1 - HOLD - DISCARD)
    served.record["pista_reservado"], served.copy, served.writes = 0, 0, False
    served.plug(9, 44100)
    served.run(1)
    assert (served.mic.blocked, served.heard) == ("closed", [])
    served.record["pista_reservado"] = 8
    served.run(3 * LOOK_S)
    served.copy, served.writes = 4, True
    assert served.comes() == ("area", 4, 3)

    def more_sound_after_each_look() -> int:
        served.say(9, served.ms())
        return served.ms()

    monkeypatch.setattr(filter_ring, "tick_ms", more_sound_after_each_look)
    layout = Layout.parse(text)
    area = served.bench.layout, beat_ms
    voice, _ = run.opened_voice(layout, area) or pytest.fail()
    served.writes, start = False, served.written()
    heard = [voice.raw_voice().pcm for _ in range(9)]
    assert np.concatenate(heard).tolist() == [*range(start, start + 8 * 18)]
    monkeypatch.setattr(run, "opened_ring", mock.Mock(return_value=None))
    assert run.opened_voice(layout, None) is None
