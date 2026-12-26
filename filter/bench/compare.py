"""Compares two builds of the filter: `compare.py <bench.dll before> <bench.dll after>`.
From the same input, both have to give the same samples, silence marks and ring."""

import json
import sys
from collections.abc import Generator
from contextlib import ExitStack, closing
from contextvars import copy_context
from functools import cache
from itertools import cycle, product, zip_longest
from pathlib import Path
from uuid import uuid4

import numpy as np
from bench import BUILT, Bench, clock
from numpy.typing import NDArray

from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring import Layout, Ring, target_of
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.preset_of import preset_of
from ritmelli.ports.shared_memory.run import open_existing

TEXT = (Path(__file__).parents[1] / "abi" / "ring.layout.json").read_text("utf-8")
LAYOUT = Layout.parse(TEXT)
FIELDS = {
    field["name"]: slice(field["offset"], field["offset"] + field["size"])
    for field in json.loads(TEXT)["MicFxAnel"]["fields"]
}
MICROPHONE = "{a1b2c3d4-0000-4000-8000-000000000001}"
ANOTHER = "{a1b2c3d4-0000-4000-8000-000000000002}"
EFFECTS = ["none", *(each.id for each in effects())]
CHAINS = ("filter",), ("first", "second"), ("voice only", "host")
SCENES = [*product((48000, 44100, 16000), (1, 2), CHAINS)]
N = len(SCENES)
STATES = "unpicked", "no app", "music", "mute", "voice track", "no changer", "silence"
CHANGES = [*STATES, "effect", "effect", "opened again"]
Steps = Generator[tuple[str, dict[str, object]], None, None]
preset = cache(preset_of)


def seen(memory: NDArray[np.uint8]) -> dict[str, object]:
    """The ring as it is now, where an owner counts only as there or not."""
    readers = memory.copy().view(LAYOUT.ring)["leitor"]
    readers["dono"] = readers["dono"].astype(bool)
    fields = {name: memory[part].tobytes() for name, part in FIELDS.items()}
    owners = {name: any(fields[name]) for name in ("voz_dono", "fx_dono")}
    return {**fields, **owners, "leitor": readers.tobytes()}


def noise(draw: np.random.Generator, *shape: int) -> NDArray[np.float32]:
    return draw.standard_normal(shape, np.float32) * np.float32(draw.random())


def lap(ring: Ring, draw: np.random.Generator, on: set[str]) -> None:
    """What the app writes before a block, and then the voice changer."""
    if "no app" not in on:
        ring.target(target_of(ANOTHER if "unpicked" in on else MICROPHONE))
        ring.heartbeat("mute" in on)
        if "music" in on:
            ring.write(noise(draw, BLOCK, 2))
    if "no changer" not in on:
        ring.voice_track_on("voice track" in on)
        ring.voice_track_write(noise(draw, BLOCK))


def play(seed: int) -> Steps:
    """The sequence of that seed on the build of this context: a block of each size, all
    after a change. Blocks end on each side of the time limits of the ring. The music
    starts near the end of its ring. A scene ends with an effect held for a second of
    voice and one of silence. The voice only filter feeds the host. A block marked as
    silence holds other samples. A voice goes quiet, loud, quiet, for the noise gate."""
    draw, now = np.random.default_rng(seed), [LAYOUT.constants["MICFX_APP_MS"]]
    plan = [*zip_longest(draw.choice(CHANGES, 960), draw.permutation(range(1, 961)))]
    held = cycle(draw.permutation(EFFECTS))
    for turn, (rate, channels, who) in enumerate(SCENES):
        name, on, effect = rf"Local\RitmelliTest{uuid4().hex}", set[str](), "none"
        at = f"{rate} Hz, channels {channels}, {' and '.join(who)}"
        with ExitStack() as closes:
            clock(now[0])
            closes.callback(clock, -1)
            made = (Bench(name, MICROPHONE, rate, channels, x == "host") for x in who)
            filters = [closes.enter_context(closing(each)) for each in made]
            filters[0].unlock()
            filters[0].voice_only("host" in who)
            filters[0].lock()
            if (mapped := open_existing(name, LAYOUT.size)) is None:
                raise OSError("no ring")
            memory = closes.enter_context(closing(mapped)).memory
            ring = Ring(memory, LAYOUT, lambda: now[0])
            ring.write(noise(draw, LAYOUT.constants["MICFX_QUADROS"] - BLOCK, 2))
            yield f"{at}, open", seen(memory)
            for changed, size in (*plan[turn::N], ("effect", rate), ("silence", rate)):
                on = {changed} if size == rate else on ^ {changed}
                if changed == "effect":
                    effect = next(held) if size == rate else draw.choice(EFFECTS)
                    ring.preset(preset(effect, rate))
                now[0] += int(draw.choice([249, 250, 251, 499, 500, 501]))
                clock(now[0])
                lap(ring, draw, on)
                what = ", ".join([effect, *(each for each in STATES if each in on)])
                voice, silent = noise(draw, size, channels), "silence" in on
                voice[np.arange(size) * 3 // size != 1] *= 0.01
                for n in (0, 1) if "host" in who else [size % len(who)]:
                    if changed == "opened again":
                        filters[n].unlock()
                        filters[n].lock()
                        yield f"{at}, {who[n]} opened again", seen(memory)
                    heard, silent = filters[n].block(voice + silent, silent)
                    voice = np.array(heard, np.float32)
                    got = {"samples": voice.tobytes(), "silence mark": silent}
                    yield f"{at}, {size} frames on {who[n]}, {what}", got | seen(memory)
            for each in filters:
                each.close()
                yield f"{at}, close", seen(memory)


def answers(built: Path, seed: int) -> Steps:
    """The sequence on that build, up to a call it refuses."""
    context, steps = copy_context(), play(seed)
    context.run(BUILT.set, built)
    try:
        while step := context.run(next, steps, None):
            yield step
    except OSError as error:
        yield str(error), {}
        raise
    finally:
        context.run(steps.close)


def difference(before: Path, after: Path, seed: int) -> str:
    """The first operation that the two builds answer in two ways, and what differs."""
    with closing(answers(before, seed)) as old, closing(answers(after, seed)) as new:
        for (did, was), (done, now) in zip(old, new, strict=True):
            if did != done:
                return f"before: {did}; after: {done}"
            if names := [name for name in was if was[name] != now[name]]:
                return f"{did}: {', '.join(names)}"
    return ""


def main(before: Path, after: Path) -> None:
    for seed in range(10):
        if found := difference(before, after, seed):
            sys.exit(f"seed {seed}: {found}")
        print(f"seed {seed}: no difference")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
