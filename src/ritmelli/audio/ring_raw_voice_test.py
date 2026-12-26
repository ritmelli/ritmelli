from collections.abc import Callable
from typing import Any, ClassVar

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.ring import Layout, RawLook, Ring
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.ring_test import text as text

MIC = 25684882
OTHER = 4057
READ = "batida_app pista_reservado voz_escrito voz_taxa voz_batida voz_dono voz".split()


class Meddled(np.ndarray[tuple[int, ...], np.dtype[np.uint8]]):
    """Memory that another side writes, in 9 ms, right before the ring reads a field."""

    before: ClassVar[dict[int, Callable[[], None]]] = {}

    def __getitem__(self, key: Any, /) -> Any:
        Meddled.before.pop(self.ctypes.data, lambda: None)()
        return super().__getitem__(key)


def meddled(text: str) -> tuple[Ring, NDArray[np.void]]:
    _, record = opened(text)
    memory = record.view(np.ndarray).view(np.uint8)
    layout, view = Layout.parse(text), memory.view(Meddled)
    ring = Ring(view, layout, lambda: NOW if Meddled.before else NOW + 9)
    return ring, memory.view(record.dtype)


def test_a_look_copies_the_new_sound_and_tells_the_age_of_each_beat(text: str) -> None:
    ring, record = opened(text)
    voice, size = record["voz"][0], record["voz"].size
    voice[:] = np.arange(size) / 8
    record["voz_escrito"] = size - 100
    ring.raw_voice()
    record["pista_reservado"], record["alvo"], record["voz_dono"] = 0xFFFFFFFF, MIC, 3
    record["batida_app"], record["voz_batida"] = NOW - 5000, NOW - 11
    record["voz_taxa"], record["voz_escrito"] = 44100, size + 380
    look = ring.raw_voice()
    assert look[:-1] == (0xFFFFFFFF, MIC, 5000, 11, (3,), False, True, 44100)
    record["batida_app"], record["voz_escrito"] = NOW, size + 382
    last = ring.raw_voice()
    voice[:] = -1
    assert (look.pcm * 8).tolist() == [*range(size - 100, size), *range(380)]
    assert (last.voice_ms, (last.pcm * 8).tolist()) == (11, [380, 381])


def test_a_look_is_whole_up_to_half_a_ring_and_never_backwards(text: str) -> None:
    ring, record = meddled(text)
    half, written = len(record["voz"][0]) // 2, record["voz_escrito"]

    def look(end: int, after_the_copy: int) -> tuple[int, bool]:
        written[0] = end
        Meddled.before[record["voz"].ctypes.data] = lambda: written.fill(after_the_copy)
        given = ring.raw_voice()
        return len(given.pcm), given.whole

    assert [look(half, half), look(half, half)] == [(half, True), (0, True)]
    assert look(2 * half + 1, 2 * half + 1) == (half + 1, False)
    assert [look(480, 480), look(960, 960)] == [(0, False), (480, True)]
    assert [look(1440, half + 960), look(1920, 1920)] == [(480, True), (480, True)]
    assert [look(2400, half + 1921), look(2880, 2879)] == [(480, False), (480, False)]


def test_a_look_never_has_a_write_without_the_ones_before_it(text: str) -> None:
    def look_with_a_write_before(field: str) -> RawLook:
        ring, record = meddled(text)
        slots = record["leitor"][0][:3]
        record["alvo"], slots["dono"][0], slots["ep"][0] = MIC, 11, MIC

        def write() -> None:
            record["alvo"], record["pista_reservado"], record["voz_dono"] = OTHER, 6, 4
            record["batida_app"], record["voz_batida"], slots["batida"] = NOW, NOW, NOW
            slots["dono"], slots["ep"] = (0, 12, 13), (MIC, OTHER, 0)
            record["voz_taxa"], record["voz_escrito"] = 44100, 480

        Meddled.before[record[field].ctypes.data] = write
        return ring.raw_voice()

    for field in READ:
        look = look_with_a_write_before(field)
        came, (owner, *slots) = len(look.pcm) == 480, look.source
        app = [came, look.app_ms == 9, look.permission == 6, look.target == OTHER]
        mic = [came, look.rate == 44100, look.voice_ms == 9, owner == 4, slots != [11]]
        assert (app, mic) == (sorted(app), sorted(mic)), field
        assert slots != [12] or look.target == OTHER, field
        assert look.stranger or not came, field
        assert {look.app_ms, look.voice_ms} <= {9, NOW + 9}, field


def test_the_source_changes_when_a_copy_takes_over_opens_or_closes(text: str) -> None:
    ring, record = opened(text)
    record["alvo"], slots = MIC, record["leitor"][0]

    def source(owner: int, *taken: tuple[int, int, int]) -> tuple[int, ...]:
        record["voz_dono"] = owner
        for index, slot in enumerate(taken):
            slots["dono"][index], slots["ep"][index], slots["batida"][index] = slot
        return ring.raw_voice().source

    one, last, other = (4321 << 16) ^ 3, (40004 << 16) ^ 3, (12, OTHER, NOW)
    full = [(one, MIC, NOW), (11, MIC, NOW), *[other] * 5, (last, MIC, NOW)]
    assert source(last, *full) == (last, one, 11, last)
    assert source(one, (one, MIC, NOW + 9), (11, MIC, 5)) == (one, one, 11, last)
    assert source(one, (0, MIC, 995)) == (one, -995, 11, last)
    assert source(one, (0, MIC, 996), other) == (one, -996, last)
    assert source(one, *full[:-1], (0, MIC, 7)) == (one, one, 11, -7)
    voice, first, second = ((2000 << 16) ^ count for count in (121, 122, 125))
    both = source(voice, (first, MIC, NOW), (second, MIC, 131072125))
    slots["dono"][1] = 0
    assert both == (voice, first, second, -7)
    assert ring.raw_voice().source == (voice, first, -131072125, -7)


def test_a_stranger_is_a_live_copy_with_no_mic_or_eight_live_ones(text: str) -> None:
    ring, record = opened(text)
    slots, beat = record["leitor"][0], Layout.parse(text).constants["MICFX_BATIDA_MS"]
    slots["dono"], slots["ep"], slots["batida"] = 1, MIC, NOW - beat

    def stranger(index: int, *slot: int) -> bool:
        slots["dono"][index], slots["ep"][index], slots["batida"][index] = slot
        return ring.raw_voice().stranger

    assert [stranger(7, 1, MIC, NOW - beat - n) for n in (0, 1)] == [True, False]
    assert [stranger(7, 0, 0, NOW), stranger(6, 1, 0, NOW - beat - 1)] == [False, False]
    assert [stranger(6, 1, 0, NOW - beat), stranger(6, 1, 0, NOW + 5)] == [True, True]
