import mmap
import struct
import sys
import uuid

import numpy as np
import pytest

from ritmelli.audio import live_input
from ritmelli.audio.live_input_test import buffer
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.ports.shared_memory.run import open_existing
from ritmelli.ports.sound_device import start

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shared memory")


def ring_name() -> str:
    return f"Local\\RitmelliTestLive-{uuid.uuid4().hex}"


def test_open_live_reads_the_tone_from_a_mapped_ring_and_closes_its_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = ring_name()
    monkeypatch.setattr(start, "LIVE_INPUT", name)
    tone = np.sin(2 * np.pi * 1000 * np.arange(BLOCK) / RATE).astype(np.float32)
    image = buffer(len(tone))
    image[40:].view("<f4")[: len(tone)] = tone
    with mmap.mmap(-1, live_input.SIZE, tagname=name) as made:
        made[:] = image.tobytes()
        opened = start.open_live()
        assert opened is not None
        live, close = opened
        try:
            got = live.take(BLOCK)
        finally:
            close()
        assert struct.unpack_from("<q", made, 24) == (BLOCK,)
    np.testing.assert_array_equal(got, tone, strict=True)
    assert open_existing(name, live_input.SIZE) is None


def test_open_live_returns_none_when_no_ring_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(start, "LIVE_INPUT", ring_name())
    assert start.open_live() is None


def test_open_live_with_wrong_magic_raises_and_closes_the_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = ring_name()
    monkeypatch.setattr(start, "LIVE_INPUT", name)
    image = buffer(1)
    image[:4] = 0
    with mmap.mmap(-1, live_input.SIZE, tagname=name) as made:
        made[:] = image.tobytes()
        with pytest.raises(ValueError, match=r"^live input has magic 0x0,"):
            start.open_live()
    assert open_existing(name, live_input.SIZE) is None
