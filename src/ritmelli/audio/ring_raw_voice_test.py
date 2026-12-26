from collections.abc import Callable
from typing import Any, ClassVar

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.ring import Layout, RawLook, Ring
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.ring_test import text as text

MIC = 25684882
OTHER = 4057
BY_THE_APP = "batida_app pista_reservado alvo".split()
BY_THE_FILTER = "voz_escrito voz_taxa voz_batida voz_dono voz".split()


class Meddled(np.ndarray[tuple[int, ...], np.dtype[np.uint8]]):
    """Memory that another side writes right before the ring reads a field."""

    before: ClassVar[dict[int, Callable[[], None]]] = {}

    def __getitem__(self, key: Any, /) -> Any:
        Meddled.before.pop(self.ctypes.data, lambda: None)()
        return super().__getitem__(key)


def meddled(text: str) -> tuple[Ring, NDArray[np.void]]:
    _, record = opened(text)
    memory = record.view(np.ndarray).view(np.uint8)
    ring = Ring(memory.view(Meddled), Layout.parse(text), lambda: NOW)
    return ring, memory.view(record.dtype)


def test_a_look_copies_the_new_sound_and_tells_the_age_of_each_beat(text: str) -> None:
    ring, record = opened(text)
    new = ring.raw_voice()
    assert (new.permission, new.target, new.rate, new.whole) == (0, 0, 0, True)
    voice = record["voz"][0]
    size = len(voice)
    voice[:] = np.arange(size)
    record["voz_escrito"] = size - 100
    ring.raw_voice()
    record["pista_reservado"], record["alvo"], record["voz_dono"] = 0xFFFFFFFF, MIC, 3
    record["batida_app"], record["voz_batida"] = NOW - 3, NOW - 11
    record["voz_taxa"], record["voz_escrito"] = 44100, size + 380
    look = ring.raw_voice()
    voice[:] = -1
    assert look[:-1] == (0xFFFFFFFF, MIC, 3, 11, (3,), False, True, 44100)
    assert look.pcm.tolist() == [*range(size - 100, size), *range(380)]
    again = ring.raw_voice()
    assert (again.pcm.tolist(), again[:-1]) == ([], look[:-1])
    said = np.array([0.1234, -1.25, 0.5], np.float32)
    voice[380:383], record["voz_escrito"] = said, size + 383
    in_one_piece = ring.raw_voice().pcm
    voice[:] = -1
    assert in_one_piece.tolist() == said.tolist()


def test_the_age_of_each_beat_is_by_the_clock_after_the_copy(text: str) -> None:
    now, (_, record) = [2**32 + NOW], meddled(text)
    memory = record.view(np.uint8).view(Meddled)
    ring = Ring(memory, Layout.parse(text), lambda: now[0])
    record["batida_app"], record["voz_batida"] = NOW, now[0] - 11

    def stall() -> None:
        now[0] += 200

    def stall_after_the_copy() -> None:
        Meddled.before[record["voz_escrito"].ctypes.data] = stall

    Meddled.before[record["voz"].ctypes.data] = stall_after_the_copy
    look = ring.raw_voice()
    assert (look.app_ms, look.voice_ms) == (2**32 + 200, 211)
    record["batida_app"], record["voz_batida"] = now[0], 0
    look = ring.raw_voice()
    assert (look.app_ms, look.voice_ms) == (0, now[0])


def test_a_look_is_whole_up_to_half_a_ring_and_never_backwards(text: str) -> None:
    ring, record = meddled(text)
    half, given = len(record["voz"][0]) // 2, list[int]()

    def whole(end: int, by_the_end_of_the_copy: int) -> bool:
        def write() -> None:
            record["voz_escrito"] = by_the_end_of_the_copy

        record["voz_escrito"] = end
        Meddled.before[record["voz"].ctypes.data] = write
        look = ring.raw_voice()
        given.append(len(look.pcm))
        return look.whole

    assert [whole(half, half), whole(2 * half + 1, 2 * half + 1)] == [True, False]
    assert [whole(480, 480), whole(960, 960)] == [False, True]
    assert [whole(1440, half + 960), whole(1920, half + 1441)] == [True, False]
    assert whole(2400, 2399) is False
    assert whole(2880, 2880) is True
    assert given == [half, half + 1, 0, 480, 480, 480, 480, 480]


def test_a_look_never_has_a_write_without_the_ones_before_it(text: str) -> None:
    def look_with_a_write_before(field: str) -> RawLook:
        ring, record = meddled(text)
        slots = record["leitor"][0][:2]
        slots["dono"], slots["ep"] = (11, 0), (MIC, 0)
        record["voz_dono"], record["alvo"] = 3, MIC

        def write() -> None:
            record["alvo"], record["pista_reservado"] = OTHER, 6
            record["batida_app"] = NOW
            slots["dono"], slots["ep"] = (0, 12), (MIC, OTHER)
            record["voz_dono"], record["voz_batida"] = 4, NOW
            record["voz_taxa"], record["voz_escrito"] = 44100, 480

        Meddled.before[record[field].ctypes.data] = write
        return ring.raw_voice()

    for field in BY_THE_APP + BY_THE_FILTER:
        look = look_with_a_write_before(field)
        came, (owner, *slots) = len(look.pcm) == 480, look.source
        app = [came, look.app_ms == 0, look.permission == 6, look.target == OTHER]
        mic = [came, look.rate == 44100, look.voice_ms == 0, owner == 4, slots != [11]]
        assert (app, mic) == (sorted(app), sorted(mic)), field
        assert slots != [12] or look.target == OTHER, field
    assert not Meddled.before
    ring, record = meddled(text)
    reader = record["leitor"][0]

    def write_as_a_stranger() -> None:
        reader["dono"][7], reader["batida"][7] = 13, NOW
        record["voz_escrito"] = 480

    Meddled.before[record["voz_escrito"].ctypes.data] = write_as_a_stranger
    look = ring.raw_voice()
    assert (len(look.pcm), look.stranger) == (480, True)


def test_the_source_changes_when_a_copy_takes_over_opens_or_closes(text: str) -> None:
    ring, record = opened(text)
    record["alvo"] = MIC

    def source(owner: int, *slots: tuple[int, int, int]) -> tuple[int, ...]:
        record["voz_dono"], reader = owner, record["leitor"][0]
        for index, slot in enumerate(slots):
            reader["dono"][index], reader["ep"][index], reader["batida"][index] = slot
        return ring.raw_voice().source

    ours, other, gone = (11, MIC, NOW), (12, OTHER, NOW), (0, MIC, 900)
    assert source(3, ours, other, gone) == (3, 11, 900)
    assert source(3, (11, MIC, NOW + 9), (13, OTHER, 5), gone) == (3, 11, 900)
    assert source(4, ours, other, gone) == (4, 11, 900)
    assert source(3, (14, MIC, NOW), other, gone) == (3, 14, 900)
    assert source(0, (0, MIC, 995), other, gone) == (0, 995, 900)
    assert source(3, (0, MIC, 995), other, (0, MIC, 990)) == (3, 995, 990)
    assert source(3, (0, MIC, 995), other, (15, OTHER, NOW)) == (3, 995)
    first, last = (4321 << 16) ^ 3, (40004 << 16) ^ 3
    full = [(first, MIC, NOW), (11, MIC, NOW), *[other] * 5, (last, MIC, NOW)]
    assert source(last, *full) == (last, first, 11, last)
    assert source(first, *full[:-1], (0, MIC, 7)) == (first, first, 11, 7)
    assert source(3, (0, MIC, NOW - 1), *full[1:]) == (3, NOW - 1, 11, last)


def test_a_stranger_is_a_live_copy_with_no_mic_or_eight_live_ones(text: str) -> None:
    ring, record = opened(text)
    record["alvo"], slots = MIC, record["leitor"][0]
    last = NOW - Layout.parse(text).constants["MICFX_BATIDA_MS"]

    def stranger(first: tuple[int, int, int], taken: int) -> bool:
        slots["dono"], slots["ep"], slots["batida"] = 1, OTHER, last
        slots["dono"][taken:] = 0
        slots["dono"][0], slots["ep"][0], slots["batida"][0] = first
        return ring.raw_voice().stranger

    of_none = [stranger((1, 0, last), 2), stranger((1, 0, last - 1), 2)]
    assert [*of_none, stranger((0, 0, NOW), 2)] == [True, False, False]
    full = [stranger((1, MIC, NOW), 8), stranger((1, MIC, last - 1), 8)]
    assert [*full, stranger((1, MIC, NOW), 7)] == [True, False, False]
    slots["ep"][6] = 0
    assert ring.raw_voice().stranger is True
    slots["batida"][6] = NOW + 5
    assert ring.raw_voice().stranger is True
    record["alvo"] = 0
    assert ring.raw_voice().stranger is True
