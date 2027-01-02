import json
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import fields, replace
from functools import partial
from typing import Any, NamedTuple
from unittest.mock import Mock

import pytest

from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.session.cut import Cut
from ritmelli.ports.session.cut_test import (
    ALPHABETS,
    STARTS,
    Encode,
    Limits,
    Songs,
    cut,
    encoded,
    follows_the_rule,
)

CUT = "ritmelli.ports.session.cut"
SEED = 4821
LETTERS = (
    "aZ",
    "\u00e9e\u0301\U0001f1e7\U0001f3fb",
    "\u6b4c",
    "\U0001f3b5",
    "7\u0661\u0967",
    "\"'\\/%20",
    "\x00\x1f\x7f",
    " \t\r\n\u2028",
    "".join(map(chr, range(0x250))),
    "".join(map(chr, (*range(0x2000, 0x2070), 0x3000, 0xFE0F, 0xFEFF, 0xD83C))),
)
NUMBERS = (None, 0, 0.0, -0.0, 128, 128.25, 245.5, 1 / 3, 0.1 + 0.2, 1e-7, 300, 1e300)

type Draws = dict[object, Callable[[], Any]]


class Drawn(NamedTuple):
    encode: Encode
    songs: Songs
    raw: str
    limits: Limits
    unopened: int


def draws(draw: random.Random, letters: int) -> Draws:
    """What draws each type of field: the texts are few, so that they repeat."""
    some = draw.choice((LETTERS[:1], draw.sample(LETTERS, 2), LETTERS))
    at, starts = ord(draw.choice(ALPHABETS)), ("http://", *STARTS)
    kinds = (*some, "".join(some), starts, [*map(chr, range(at, at + 20))])

    def text(size: int) -> str:
        return "".join(draw.choices(draw.choice(kinds), k=size))[:size]

    short = [text(n) for n in (0, 1, draw.randrange(letters), letters - 1, letters)]
    long = [text(letters + n) for n in (1, 2, *draw.sample(range(3, 301), 2))]
    odds, few = draw.choice((0.02, 0.1, 0.5, 1)), draw.choice((2, 3, 5))

    def some_text() -> str:
        return draw.choice(long if draw.random() < odds else short[:few])

    return {
        str: some_text,
        str | None: lambda: some_text() if draw.random() < 0.7 else None,
        float | None: lambda: draw.choice(NUMBERS),
        Tempo | None: lambda: draw.choice((None, Tempo(*draw.choices(NUMBERS, k=2)))),
        bool: lambda: draw.choice((False, True)),
    }


def song[Song: (Track, Entry)](kind: type[Song], by_type: Draws) -> Song:
    known = [each for each in fields(kind) if each.type in by_type]
    return kind(**{each.name: by_type[each.type]() for each in known})


def beside_the_songs(draw: random.Random) -> Snapshot:
    anchor = Anchor(draw.getrandbits(40), draw.choice((0.0, 1.5, draw.random())))
    playback = PlaybackState(
        status=draw.choice(("idle", "loading", "playing", "paused", "ended")),
        anchor=draw.choice((None, anchor)),
    )
    mix = MixState(volume=draw.choice((0.0, 0.25, 1.0, draw.random())))
    slices = draw.sample((mix, playback, QueueState(), LibraryState()), 4)
    rev = draw.choice((0, 7, draw.getrandbits(40)))
    return Snapshot(rev, State({type(each): each for each in slices}))


def snapshot(draw: random.Random) -> Drawn:
    """A snapshot, and limits that keep what the real ones do: too many entries are
    always opened, what is not opened is below the size, and the track fits once cut."""
    long = round(10 ** draw.uniform(1, 3))
    most = long if draw.random() < 0.03 else draw.choice((2, 3, 5, 10))
    letters = 1000 if most <= 10 and draw.random() < 0.12 else draw.randint(1, 30)
    few, many = draw.randrange(most), draw.randint(most + 3, most * 3)
    count = draw.choice((0, 1, few, most - 1, most, most + 1, most + 2, many))
    by_type, encode = draws(draw, letters), partial(encoded, beside_the_songs(draw))
    track = song(Track, by_type) if draw.random() < 0.7 else None
    songs = [song(Entry, by_type) for _ in range(draw.choice((1, 2, 5)))]
    entries = [replace(e, qid=by_type[str]()) for e in draw.choices(songs, k=count)]
    cut_track = track and cut(track, letters)
    kept = [cut(each, letters) for each in entries[: draw.randint(0, most)]]
    at = len(encode(*draw.choice(((track, entries[:most]), (cut_track, kept)))))
    size = draw.choice((at - 1, at, at + 1, at * 20))
    size, raw = max(size, len(encode(cut_track, [])) + 1), encode(track, entries)
    highest = min(size, len(raw) if count > most else size) - 1
    unopened = min(highest, len(raw) + draw.choice((-len(raw), -1, 0, 1)))
    return Drawn(encode, (track, entries), raw, Limits(most, letters, size), unopened)


def last_step(drawn: Drawn, out: str) -> str:
    """The last step of the rule that changed this snapshot."""
    (track, entries), most = drawn.songs, drawn.limits.entries
    kept = len(json.loads(out)["state"]["queue"]["items"])
    if out == drawn.raw:
        return "nothing changed"
    if kept < len(entries[:most]):
        return "as many entries as fit" if kept else "no entry left"
    whole = out == drawn.encode(track, entries[:most])
    return "only the first entries" if whole else "texts cut"


def test_any_snapshot_goes_out_by_the_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    draw, steps, loads = random.Random(SEED), Counter[str](), Mock(wraps=json.loads)
    monkeypatch.setattr(json, "loads", loads)
    for n in range(2000):
        drawn = snapshot(draw)
        monkeypatch.setattr(f"{CUT}.QUEUE_ITEMS", float(drawn.limits.entries))
        monkeypatch.setattr(f"{CUT}.CUT_TEXT_LETTERS", float(drawn.limits.letters))
        monkeypatch.setattr(f"{CUT}.TEXT_MESSAGE_BYTES", float(drawn.limits.size))
        monkeypatch.setattr(f"{CUT}.UNOPENED_BYTES", float(drawn.unopened))
        loads.reset_mock()
        try:
            out, opened = Cut.shortened(drawn.raw), loads.called
            assert opened == (len(drawn.raw) > drawn.unopened)
            assert follows_the_rule(drawn.encode, drawn.songs, out, drawn.limits)
            steps[last_step(drawn, out) if opened else "not opened"] += 1
        except Exception as error:
            error.add_note(f"{n} of seed {SEED}: {drawn.limits}, {drawn.unopened=}")
            raise
    assert len(steps) == 6 and min(steps.values()) >= 100, steps
