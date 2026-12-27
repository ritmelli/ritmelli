from collections.abc import Callable
from typing import Any, ClassVar

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.ring import Layout, RawVoiceState, Ring
from ritmelli.audio.ring_test import NOW, Recording, opened
from ritmelli.audio.ring_test import text as text

LATER = NOW + 9
MIC = 25684882
OTHER = 4057
READ = "batida_app pista_reservado voz_batida".split()


class Meddled(np.ndarray[tuple[int, ...], np.dtype[np.uint8]]):
    """Memory that the app and the filter write right before the ring reads a field."""

    before: ClassVar[dict[int, Callable[[], None]]] = {}

    def __getitem__(self, key: Any, /) -> Any:
        Meddled.before.pop(self.ctypes.data, lambda: None)()
        return super().__getitem__(key)


def meddled(text: str) -> tuple[Ring, NDArray[np.void]]:
    _, record = opened(text)
    memory = record.view(np.ndarray).view(np.uint8)
    layout, view = Layout.parse(text), memory.view(Meddled)
    ring = Ring(view, layout, lambda: NOW if Meddled.before else LATER)
    return ring, memory.view(record.dtype)


def test_the_state_has_the_permission_the_target_and_the_age_of_each_beat(
    text: str,
) -> None:
    ring, record = opened(text)
    record["pista_reservado"], record["alvo"] = 0xFFFFFFFF, 0x80000001
    record["batida_app"], record["voz_batida"] = NOW - 5000, NOW - 11
    assert ring.voice_state() == RawVoiceState(
        permission=0xFFFFFFFF,
        target=0x80000001,
        app_ms=5000,
        voice_ms=11,
        stranger=False,
    )


def test_a_new_beat_never_comes_without_what_was_written_before_it(text: str) -> None:
    def state_with_a_write_before(field: str) -> RawVoiceState:
        ring, record = meddled(text)
        slot = record["leitor"][0][:1]

        def write() -> None:
            record["alvo"], record["pista_reservado"] = OTHER, 6
            slot["dono"], slot["batida"] = 12, LATER
            record["batida_app"], record["voz_batida"] = LATER, LATER

        Meddled.before[record[field].ctypes.data] = write
        return ring.voice_state()

    for field in READ:
        state = state_with_a_write_before(field)
        assert not Meddled.before, field
        app = [state.app_ms == 0, state.permission == 6, state.target == OTHER]
        assert app == sorted(app), field
        assert state.stranger or state.voice_ms != 0, field
        assert min(state.app_ms, state.voice_ms) >= 0, field


def test_a_stranger_is_a_live_slot_with_no_microphone(text: str) -> None:
    ring, record = opened(text)
    slots, beat = record["leitor"][0], Layout.parse(text).constants["MICFX_BATIDA_MS"]
    record["alvo"], slots["dono"], slots["ep"], slots["batida"] = MIC, 1, MIC, NOW

    def stranger(owner: int, beat_at: int) -> bool:
        slots["dono"][7], slots["ep"][7], slots["batida"][7] = owner, 0, beat_at
        return ring.voice_state().stranger

    assert not ring.voice_state().stranger
    assert [stranger(1, NOW), stranger(1, NOW - beat)] == [True, True]
    assert [stranger(1, NOW - beat - 1), stranger(0, NOW)] == [False, False]


def test_reading_the_state_takes_no_voice_and_writes_nothing(text: str) -> None:
    ring, record = opened(text)
    record["voz"][0][:480], record["voz_escrito"] = 0.5, 480
    record["leitor"] = 7
    record["alvo"], record["leitor"]["batida"][0][0] = 7, NOW - 1
    before = record.tobytes()
    Recording.writes.clear()
    ring.voice_state()
    assert Recording.writes == []
    assert record.tobytes() == before
    views, _ = ring.voice()
    assert [view.tolist() for view in views] == [[0.5] * 480]
