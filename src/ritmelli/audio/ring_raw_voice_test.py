import numpy as np
import pytest

from ritmelli.audio.device import Nothing
from ritmelli.audio.lap_session_voice_test import OTHER, SHARE, Bench
from ritmelli.audio.lap_session_voice_test import bench as bench
from ritmelli.audio.messages import CutVoice, ShareVoice
from ritmelli.audio.raw_voice.gate import Gate, RawBlock
from ritmelli.audio.raw_voice.gate_test import Seen
from ritmelli.audio.ring import Ring
from ritmelli.audio.ring_test import NOW
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.run_test import detached as detached


@pytest.mark.parametrize("change", [CutVoice(True), ShareVoice(False), None])
def test_a_delayed_heartbeat_cannot_renew_an_old_permission(
    bench: Bench, change: CutVoice | ShareVoice | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, record, out = Gate(), bench.record, list[RawBlock]()
    ms = -1000
    bench.clock = lambda: NOW + ms

    def read(t: int) -> None:
        pcm = np.zeros(480, np.float32)
        if t == 4:
            pcm[-144:] = 1
        age = NOW + t - int(record["batida_app"][0])
        permission, target = int(record["pista_reservado"][0]), int(record["alvo"][0])
        out.extend(gate.take(t / 1000, Seen(permission, target, age, pcm=pcm), None))

    bench.after(SHARE)
    for ms in range(-996, 0, 10):
        bench.lap.run(10 + ms / 1000)
        read(ms)
    assert out
    ms = -2
    bench.lap.run(9.998)
    write = Ring.session_voice

    def pause(ring: Ring, permission: int) -> None:
        nonlocal ms
        write(ring, permission)
        if change is None:
            bench.sound.use(Nothing(), OTHER)
        else:
            bench.sound.send(change)
        for t in (4, 14, 24, 34, 44, 54, 58):
            read(t)
        ms = 96

    ms = 0
    with monkeypatch.context() as patch:
        patch.setattr(Ring, "session_voice", pause)
        bench.lap.run(10)
    beat = int(record["batida_app"][0])
    for t in (97, 107, 117, 127, 137, 147, 155):
        read(t)
    ms = 156
    bench.lap.run(10.156)
    read(157)
    assert sum(np.count_nonzero(block.pcm) for block in out) == 0
    assert beat == NOW
    assert int(record["pista_reservado"][0]) == (2 if change is None else 0)


def test_the_microphone_is_chosen_after_sampling_the_clock(bench: Bench) -> None:
    def switch() -> int:
        bench.sound.use(Nothing(), OTHER)
        return NOW

    bench.clock = switch
    bench.after(SHARE)
    assert int(bench.record["alvo"][0]) == OTHER
