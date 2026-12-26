import json
import os
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.ring import Layout, Ring
from ritmelli.audio.voice_changer.converter import Converter, Models, Reference
from ritmelli.audio.voice_changer.speaker_pitch import (
    PitchMeasure,
    hz_or_none,
    semitone_shift,
)
from ritmelli.audio.voice_changer.writer import Measuring, Writer
from ritmelli.ports.realtime.run import high_priority, sound_thread, trim_memory
from ritmelli.ports.shared_memory.run import open_existing, tick_ms
from ritmelli.ports.voice_changer import models
from ritmelli.ports.voice_changer.tuning import RING_WAIT_S, RING_WAIT_STEP_S

CANNOT_RUN = 2
NO_FILTER = 3
USAGE = "--voice-changer takes the json of voice_engine, voice, speaker_hz and layout"
OpenedRing = tuple[Ring, Callable[[], None]]


class Wiring(NamedTuple):
    open_ring: Callable[[], OpenedRing | None]
    load: Callable[[], tuple[Reference, Models]]
    not_on_the_card: type[Exception]


def say(line: str) -> None:
    os.write(sys.stdout.fileno(), f"{line}\n".encode("ascii", "backslashreplace"))


def listen(lines: Iterable[str], stopped: Event) -> None:
    for line in lines:
        if line.strip() == "stop":
            break
    stopped.set()


def serve(
    opened: OpenedRing, converter: Converter, measure: Measuring | None, stopped: Event
) -> int:
    ring, close_ring = opened
    writer = Writer(ring, converter, measure, say, sound_thread)
    writer.run(lambda: not stopped.is_set())
    close_ring()
    if writer.error is not None:
        say(f"error convert {writer.error}")
    end = {**asdict(writer.stats), "semitone_shift": converter.semitone_shift}
    sys.stderr.write(f"end {json.dumps(end)}\n")
    return 0


def start(
    tom_hz: float, speaker_hz: float | None, stopped: Event, wiring: Wiring
) -> int:
    began = monotonic()
    while (opened := wiring.open_ring()) is None:
        if monotonic() - began >= RING_WAIT_S:
            say("error filter no microphone with the filter in use")
            return NO_FILTER
        sleep(RING_WAIT_STEP_S)
    _, close_ring = opened
    high_priority()
    try:
        reference, loaded = wiring.load()
    except Exception as error:
        close_ring()
        off_the_card = isinstance(error, wiring.not_on_the_card)
        diagnostics.fault(error, "load", expected=off_the_card)
        reason = "card" if off_the_card else "engine"
        say(f"error {reason} {type(error).__name__}: {error}")
        return CANNOT_RUN
    if stopped.is_set():
        close_ring()
        return 0
    shift = 0.0 if speaker_hz is None else semitone_shift(tom_hz, speaker_hz)
    converter = Converter(reference, loaded, shift)
    converter.warm(trim_memory)
    measure = PitchMeasure(tom_hz) if speaker_hz is None else None
    return serve(opened, converter, measure, stopped)


def opened_ring(layout: Layout) -> OpenedRing | None:
    mapped = open_existing(layout.map, layout.size)
    if mapped is None:
        return None
    return Ring(mapped.memory, layout, tick_ms), mapped.close


def main(args: Sequence[str]) -> int:
    try:
        [given] = args
        asked = json.loads(given)
        voice_engine = Path(asked["voice_engine"])
        voice = Path(asked["voice"])
        speaker_hz = asked["speaker_hz"]
        layout = Path(asked["layout"])
    except (ValueError, KeyError, TypeError):
        print(USAGE, file=sys.stderr)
        return CANNOT_RUN
    try:
        tom_hz = hz_or_none(json.loads((voice / "voz.json").read_bytes()).get("tom_hz"))
    except Exception:
        tom_hz = None
    if tom_hz is None:
        say("error voice no voz.json with the tom_hz of a voice pitch")
        return CANNOT_RUN
    stopped = Event()
    Thread(target=listen, args=(sys.stdin, stopped), daemon=True).start()
    from ritmelli.ports.onnx.session import NotOnTheCard, on_card

    parsed = Layout.parse(layout.read_text("utf-8"))
    wiring = Wiring(
        lambda: opened_ring(parsed),
        lambda: models.load(voice_engine, voice, on_card),
        NotOnTheCard,
    )
    return start(tom_hz, speaker_hz, stopped, wiring)
