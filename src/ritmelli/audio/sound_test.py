import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.device import Memory
from ritmelli.audio.feeder import Decoder, Feed
from ritmelli.audio.feeder_test import Frozen, Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import (
    BLOCK,
    AudioEvent,
    Continue,
    DryOut,
    Hold,
    Load,
    MonitorMusic,
    MusicGain,
    Started,
)
from ritmelli.audio.ring import Layout, Ring
from ritmelli.audio.ring_test import NOW, opened
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Metered, Sound


class Heard(list[tuple[AudioEvent, str]]):
    def __init__(self) -> None:
        super().__init__()
        self.changed = threading.Condition()

    def __call__(self, event: AudioEvent) -> None:
        with self.changed:
            self.append((event, threading.current_thread().name))
            self.changed.notify_all()

    def wait(self, kind: type[AudioEvent], count: int) -> bool:
        with self.changed:
            return self.changed.wait_for(
                lambda: sum(isinstance(event, kind) for event, _ in self) >= count, 1
            )


class Realtime(list[str]):
    def __call__(self) -> Callable[[], None]:
        self.append("enter")
        return lambda: self.append("undo")


def drawer(*decoders: Decoder | Exception) -> Callable[[str], Decoder]:
    open_decoder = opener(*decoders)
    return lambda stream: open_decoder(stream, 0.0)


def reading(
    text: str, behind: int
) -> tuple[Callable[[], tuple[Ring, Callable[[], None]]], NDArray[np.void]]:
    _, record = opened(text)
    reader = record["leitor"][0]
    reader["dono"][0], reader["batida"][0] = 1, NOW

    def read() -> int:
        reader["lido"][0] = record["escrito"][0] - behind
        return NOW

    ring = Ring(record.view(np.uint8), Layout.parse(text), read)
    return lambda: (ring, lambda: None), record


def test_a_load_plays_at_the_ring_target_and_starts_on_the_pump(text: str) -> None:
    open_ring, record = reading(text, BLOCK)
    heard = Heard()
    tape = opener(Tape(np.full((3000 * BLOCK, 2), 0.5, np.float32), None))
    sound = Sound(
        open_ring, no_dll, tape, drawer(), 12000, Realtime(), heard, None, None
    )
    assert sound.meter() is None
    sound.use(Memory(), 123)
    sound.start()
    sound.send(MusicGain(0.5))
    sound.send(MonitorMusic(True, 1.0))
    sound.feed(0, Feed(1, "a.webm", 0.0, False, False))
    sound.send(Load(7, 0, 1, 0.0))
    assert heard.wait(Started, 1)
    meter, target = sound.meter(), int(record["alvo"][0])
    played = bool((record["dados"][0] == 0.25).any())
    sound.stop()
    [started] = [event for event, _ in heard if isinstance(event, Started)]
    assert (started.token, started.seconds, target) == (7, 0.0, 123)
    assert {name for _, name in heard} == {"ritmelli-pump"}
    assert meter is not None and meter.frame > started.frame
    assert (meter.ring, meter.readers, played) == (True, 1, True)
    assert (meter.track, meter.out) == (0.5, 0.25)


def test_halt_and_stop_free_a_stuck_read_and_stop_joins_the_threads(text: str) -> None:
    first, second, third, realtime = Frozen(), Frozen(), Frozen(), Realtime()
    tape = opener(first, second, third)
    sound = Sound(
        reading(text, BLOCK)[0],
        no_dll,
        tape,
        drawer(),
        12000,
        realtime,
        Heard(),
        None,
        None,
    )
    sound.start()
    ours = [t for t in threading.enumerate() if t.name.startswith("ritmelli-")]
    sound.feed(0, Feed(1, "a.webm", 0.0, False, False))
    assert first.reading.wait(1)
    sound.feed(1, Feed(1, "b.webm", 0.0, False, False))
    assert second.reading.wait(1)
    sound.halt(1)
    assert (second.closed.wait(1), first.closed.wait(0.2)) == (True, False)
    sound.feed(1, Feed(2, "b.webm", 0.0, False, False))
    assert third.reading.wait(1)
    began = time.monotonic()
    sound.stop()
    closed = (first.closed.is_set(), third.closed.is_set())
    assert (time.monotonic() - began < 1, closed) == (True, (True, True))
    names = sorted(t.name for t in ours)
    threads = ("feeder-0", "feeder-1", "planner", "pump", "sound", "waveform")
    assert names == [f"ritmelli-{n}" for n in threads]
    assert [(t.daemon, t.is_alive()) for t in ours] == [(True, False)] * 6
    assert realtime == ["enter", "undo"]


def test_a_dry_out_is_an_m1_line_and_a_log_that_fails_holds_back_no_event(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    began, kept, said = time.time(), tmp_path / "m1.jsonl", dict[Path, int]()
    for log in (kept, tmp_path / "gone" / "m1.jsonl"):
        heard, tape = Heard(), opener(Tape(music(0.5), None))
        sound = Sound(
            reading(text, 0)[0],
            no_dll,
            tape,
            drawer(),
            12000,
            Realtime(),
            heard,
            log,
            None,
        )
        sound.start()
        assert heard.wait(DryOut, 2)
        sound.feed(0, Feed(1, "a.webm", 0.0, False, False))
        sound.send(Load(7, 0, 1, 0.0))
        assert heard.wait(Started, 1)
        meter = sound.meter()
        sound.stop()
        said[log] = sum(isinstance(event, DryOut) for event, _ in heard)
        assert meter is not None and meter.headroom_min_ms == 0.0
        assert meter.dry_outs >= 2 and meter.lap_max_ms > 0
    lines = [json.loads(line) for line in kept.read_text("utf-8").splitlines()]
    assert len(lines) == said[kept] >= 2
    assert {(line.pop("event"), began <= line.pop("time")) for line in lines} == {
        ("DryOut", True)
    }
    assert {(*line, line["readers"]) for line in lines} == {
        ("at", "lap_ms", "state", "readers", "level_db", 1)
    }
    assert capsys.readouterr().err.count("the m1 log failed") == 1


def test_the_sound_mixer_tells_the_deck_on_air_and_publishes_each_block() -> None:
    deck, blocks = Deck(2), list[None]()
    mixer = Metered([Deck(2), deck], Levels(0.85), {}, lambda: blocks.append(None))
    states = [mixer.state()]
    mixer.inbox.append(Load(7, 1, 1, 0.0))
    mixer.render()
    states.append(mixer.state())
    deck.put(1, music(0.5))
    deck.end(1, BLOCK)
    for commands in ([], [Hold(8, 1)], [Continue(9, 1)]):
        mixer.inbox.extend(commands)
        mixer.render()
        states.append(mixer.state())
    told = ["silent", "loading", "playing", "paused", "silent"]
    assert (states, len(blocks), mixer.blocks_played) == (told, 4, 1)
    assert mixer.seconds == 0.01
