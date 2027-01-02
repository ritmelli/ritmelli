import mmap
import sys
from dataclasses import replace
from unittest import mock

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.ring import Layout
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.shared_memory import filter_ring, run
from ritmelli.ports.shared_memory.run_test import unique

TARGET = 25684882


class Filter:
    """What the filter of one microphone writes in a test ring, and the target that the
    app writes there. The voice is a ramp: each sample is the count of the frames before
    it."""

    def __init__(self, layout: Layout, memory: NDArray[np.uint8]) -> None:
        self.record = memory.view(layout.ring)
        self.record["magia"], self.record["versao"] = layout.magic, layout.version
        self.record["voz_escrito"] = 48000
        self.plug(TARGET, 48000)

    def plug(self, target: int, rate: int) -> None:
        slots = self.record["leitor"][0]
        slots["dono"][0], slots["ep"][0], self.record["alvo"] = 9, target, target
        self.record["voz_taxa"] = rate

    def written(self) -> int:
        return int(self.record["voz_escrito"][0])

    def say(self, frames: int, ms: int) -> None:
        voice, start = self.record["voz"][0], self.written()
        ramp = np.arange(start, start + frames)
        voice[ramp % len(voice)] = ramp
        self.record["voz_escrito"] = start + frames
        self.record["leitor"][0]["batida"][0] = ms


def test_a_ring_opens_on_its_map_and_one_of_another_version_lets_the_map_go(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    layout = Layout.parse(text)
    mapped = mock.Mock(memory=np.zeros(layout.size, np.uint8))
    opens = mock.Mock(side_effect=[None, mapped, mapped])
    monkeypatch.setattr(run, "open_existing", opens)
    monkeypatch.setattr(filter_ring, "tick_ms", lambda: 1000)
    assert filter_ring.opened_ring(layout) is None
    written = Filter(layout, mapped.memory)
    written.record["versao"] += 1
    with pytest.raises(ValueError, match=f"and version {layout.version + 1},"):
        filter_ring.opened_ring(layout)
    assert mapped.close.call_count == 1
    written.record["versao"] -= 1
    opened = filter_ring.opened_ring(layout)
    assert opened is not None
    ring, close = opened
    written.say(480, 1000)
    [voice], rate = ring.voice()
    assert (voice.tolist(), rate) == ([*range(48000, 48480)], 48000)
    assert (ring.readers(), close) == ((9,), mapped.close)
    ring.heartbeat(True)
    assert int(written.record["batida_app"][0]) == 1000
    assert opens.call_args_list == [mock.call(layout.map, layout.size)] * 3
    ticks, opens.side_effect = [1010], [mapped]
    monkeypatch.setattr(filter_ring, "tick_ms", lambda: ticks[0])
    reopened = filter_ring.opened_ring(layout)
    assert reopened is not None
    ticks[0] = 1520
    reopened[0].heartbeat(True)
    assert int(written.record["batida_app"][0]) == 1520


def test_an_effect_is_unanswered_until_a_filter_answers_it(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """A filter that refuses the effect answers it too: the app runs it then."""
    layout = Layout.parse(text)
    mapped = mock.Mock(memory=np.zeros(layout.size, np.uint8))
    opens = mock.Mock(side_effect=[None, mapped, mapped])
    monkeypatch.setattr(run, "open_existing", opens)
    assert not filter_ring.effect_unanswered(layout)
    record = mapped.memory.view(layout.ring)
    record["preset_seq"], record["preset_feito"] = 4, 2
    assert filter_ring.effect_unanswered(layout)
    record["preset_feito"], record["preset_erro"] = 4, 1
    assert not filter_ring.effect_unanswered(layout)
    assert mapped.close.call_count == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shared memory")
def test_the_answer_is_read_from_a_real_map_that_the_sound_holds_open(
    text: str,
) -> None:
    layout = replace(Layout.parse(text), map=unique())
    with mmap.mmap(-1, layout.size, tagname=layout.map):
        held = run.open_existing(layout.map, layout.size)
        assert held is not None
        record = held.memory.view(layout.ring)
        record["preset_seq"], record["preset_feito"] = 4, 2
        assert filter_ring.effect_unanswered(layout)
        record["preset_feito"] = 4
        assert not filter_ring.effect_unanswered(layout)
        assert int(record["preset_seq"][0]) == 4
        held.close()
    assert run.open_existing(layout.map, layout.size) is None
