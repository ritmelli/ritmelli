import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import fields, replace
from typing import NamedTuple
from unittest.mock import Mock

import pytest

from ritmelli.features.library.state import Tempo
from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.ports.session.cut import Cut
from ritmelli.transports.http_local import Encoded

MIB = 1024 * 1024
LETTER = "\u6b4c"
LONG = f"1{LETTER * 1000}"
HUGE = f'1"\U0001f3b5{LETTER * 996} {LETTER * 174_000}'
NOW = Track("mock:now", "Now")
ENCODED = Encoded()
NOT_TEXTS: dict[object, object] = {
    float | None: 180.5,
    Tempo | None: Tempo(92.5, None),
    bool: True,
}

type Songs = tuple[Track | None, Sequence[Entry]]
type Encode = Callable[[Track | None, Sequence[Entry]], str]


class Limits(NamedTuple):
    entries: int
    letters: int
    size: int


def queued(titles: Iterable[str]) -> list[Entry]:
    return [Entry(f"q{n}", f"mock:{n}", title) for n, title in enumerate(titles)]


SHORT = queued(f"Track {n}" for n in range(1002))


def encoded(now: Snapshot, track: Track | None, entries: Sequence[Entry]) -> str:
    playback = replace(now.state[PlaybackState], track=track)
    state = now.state.put(playback).put(QueueState(items=tuple(entries)))
    event = ENCODED.state(Snapshot(now.rev, state), Role.REMOTE).decode()
    return '{"type": "state", ' + event.partition("{")[2].strip()


def message(track: Track | None, entries: Sequence[Entry]) -> str:
    playback = PlaybackState(status="loading")
    if track and track.duration:
        playback = PlaybackState(status="playing", anchor=Anchor(48_000, 1.5))
    now = Snapshot(7, State().put(MixState(volume=0.25)).put(playback))
    return encoded(now, track, entries)


def filled(size: int, track: Track, count: int) -> list[Entry]:
    """This many entries, with the titles that give the message this many bytes."""
    letters, rest = divmod(size - len(message(track, queued([""] * count))), count)
    return queued("x" * (letters + (n < rest)) for n in range(count))


def text_fields(song: Track | Entry) -> list[str]:
    return [each.name for each in fields(song) if each.type in (str, str | None)]


def all_huge[Song: (Track, Entry)](song: Song) -> Song:
    return replace(song, **dict.fromkeys(text_fields(song), HUGE))


def each_huge[Song: (Track, Entry)](song: Song, text: str = HUGE) -> dict[str, Song]:
    """A song per text: only that one is huge, and what is no text has a value."""
    names = text_fields(song)
    others = {e.name: NOT_TEXTS[e.type] for e in fields(song) if e.name not in names}
    return {name: replace(song, **others, **{name: text}) for name in names}


def cut[Song: (Track, Entry)](song: Song, letters: int) -> Song:
    texts = {k: v[:letters] for k, v in vars(song).items() if isinstance(v, str)}
    return replace(song, **texts)


def follows_the_rule(encode: Encode, songs: Songs, out: str, limits: Limits) -> bool:
    track, entries = songs[0], songs[1][: limits.entries]
    if len(encode(track, entries).encode()) >= limits.size:
        track = track and cut(track, limits.letters)
        entries = [cut(entry, limits.letters) for entry in entries]
    kept = len(json.loads(out)["state"]["queue"]["items"])
    return (
        out == encode(track, entries[:kept])
        and len(out.encode()) < limits.size
        and (
            kept == len(entries)
            or len(encode(track, entries[: kept + 1]).encode()) >= limits.size
        )
    )


def broken(snapshots: dict[str, Songs]) -> list[str]:
    limits = Limits(1000, 1000, MIB)
    return [
        name
        for name, songs in snapshots.items()
        if not follows_the_rule(message, songs, Cut.shortened(message(*songs)), limits)
    ]


def test_a_huge_text_is_cut_in_any_field_of_the_track_or_of_an_entry() -> None:
    huge = Track("mock:now", HUGE)
    spaced = Entry("q1", "mock:1", " Next ", 128.25, HUGE, "http://" + LONG)
    digits = Entry("q2", "mock:1", "\u0661" * 1001, thumb="https://" + LONG)
    latin = replace(NOW, title="x" * 1001)
    many = [*SHORT[:89], *each_huge(SHORT[0], latin.title).values()] * 10
    growing = queued(LETTER * (1000 + 2**n) for n in range(19))
    growing += queued("\ufffd" * n for n in (1500, 2000, 2001, 200_000))
    snapshots: dict[str, Songs] = {
        "the title of the track, with no entry": (huge, []),
        "the title of the track, with 100 entries": (huge, SHORT[:100]),
        "the title of the track, with an entry too many": (huge, SHORT[:1001]),
        "each text of the track": (all_huge(NOW), SHORT[:2]),
        "each text of an entry": (NOW, [all_huge(SHORT[0])]),
        "the channel of the track, with long titles beside it": (
            replace(NOW, title=LONG, channel=HUGE, duration=180.5),
            queued(["Next", LONG, "Last"]),
        ),
        "two entries of one ref": (NOW, [spaced, digits]),
        "1,000 entries, many alike": (latin, [*many[2:], spaced, digits]),
        "titles from 1,001 to 263,144 letters": (NOW, growing),
        "a link": (replace(NOW, thumb="https://example.org/" + "a" * 2500), [spaced]),
        "http link": (replace(NOW, thumb="http://example.org/" + "a" * 2500), [spaced]),
    }
    for name, track in each_huge(NOW).items():
        snapshots[f"only the {name} of the track"] = track, []
    for name, entry in each_huge(SHORT[0]).items():
        snapshots[f"only the {name} of an entry"] = NOW, [entry]
    assert broken(snapshots) == []


def test_the_texts_are_cut_only_when_the_first_entries_do_not_fit_whole() -> None:
    long = Track("mock:now", LONG)
    titles = [LONG, *("Next" for _ in range(999)), HUGE]
    snapshots: dict[str, Songs] = {
        "an entry too many": (NOW, SHORT[:1001]),
        "two entries too many": (NOW, SHORT),
        "2,006 entries too many": (NOW, SHORT * 3),
        "1,001 too many, the last to stay huge": (NOW, queued(titles[1:] + titles)),
        "an entry too many, the only huge one": (long, queued(titles)),
        "long texts in 900 KB": (long, filled(900_000, long, 100)),
        "no track, and only long titles": (None, queued([LONG] * 1000)),
    }
    assert broken(snapshots) == []


def test_as_many_entries_as_fit_stay_when_their_sizes_differ() -> None:
    long = Track("mock:now", LONG)
    letters = {
        "the first is the longest": [1000, *[200] * 999],
        "the last is the longest": [*[200] * 999, 1000],
        "each is longer than the one before": range(1000),
        "each is shorter than the one before": range(1000, 0, -1),
    }
    snapshots: dict[str, Songs] = {
        name: (long, queued(LETTER * n for n in sizes))
        for name, sizes in letters.items()
    }
    snapshots["only 200, each a long one"] = NOW, queued([LETTER * 1000] * 200)
    snapshots["only 100, of 12 KB each"] = NOW, queued(["\U0001f3b5" * 1000] * 100)
    assert broken(snapshots) == []


def test_at_the_limit_the_texts_are_cut_and_then_the_last_entry_goes() -> None:
    kept, long = Track("mock:now", "x" * 1000), Track("mock:now", "x" * 5000)
    snapshots: dict[str, Songs] = {}
    for size in (MIB - 1, MIB, MIB + 1):
        snapshots[f"{size} bytes with whole texts"] = long, filled(size, long, 100)
        snapshots[f"{size} bytes with cut texts"] = long, filled(size, kept, 1000)
    assert broken(snapshots) == []


@pytest.mark.parametrize("size", [100_000, 100_001])
def test_only_a_message_past_unopened_bytes_is_opened_and_no_byte_changes(
    monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    raw, loads = message(NOW, filled(size, NOW, 1)), Mock(wraps=json.loads)
    monkeypatch.setattr(json, "loads", loads)
    assert (Cut.shortened(raw), loads.called) == (raw, size > 100_000)
