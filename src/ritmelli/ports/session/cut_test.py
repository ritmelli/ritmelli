import json
from collections.abc import Iterable, Sequence
from dataclasses import fields, replace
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
NOT_TEXTS: dict[object, object] = {
    float | None: 180.5,
    Tempo | None: Tempo(92.5, None),
    bool: True,
}

type Songs = tuple[Track | None, Sequence[Entry]]


def queued(titles: Iterable[str]) -> list[Entry]:
    return [Entry(f"q{n}", f"mock:{n}", title) for n, title in enumerate(titles)]


SHORT = queued(f"Track {n}" for n in range(1001))


def message(track: Track | None, entries: Sequence[Entry]) -> str:
    playback = PlaybackState(track=track, status="loading")
    if track and track.duration:
        playback = PlaybackState(track, "playing", anchor=Anchor(48_000, 1.5))
    state = State().put(MixState(volume=0.25)).put(playback)
    state = state.put(QueueState(items=tuple(entries)))
    event = Encoded().state(Snapshot(7, state), Role.REMOTE).decode()
    return '{"type": "state", ' + event.partition("{")[2].strip()


def filled(size: int, track: Track, count: int) -> list[Entry]:
    """This many entries, with the titles that give the message this many bytes."""
    room = size - len(message(track, queued([""] * count)))
    letters, rest = divmod(room, count)
    return queued("x" * (letters + (n < rest)) for n in range(count))


def text_fields(song: Track | Entry) -> list[str]:
    return [each.name for each in fields(song) if each.type in (str, str | None)]


def all_huge[Song: (Track, Entry)](song: Song) -> Song:
    return replace(song, **dict.fromkeys(text_fields(song), HUGE))


def each_huge[Song: (Track, Entry)](song: Song) -> dict[str, Song]:
    """A song per text: only that one is huge, and what is no text has a value."""
    names = text_fields(song)
    others = {e.name: NOT_TEXTS[e.type] for e in fields(song) if e.name not in names}
    return {name: replace(song, **others, **{name: HUGE}) for name in names}


def cut[Song: (Track, Entry)](song: Song) -> Song:
    texts = {k: v[:1000] for k, v in vars(song).items() if isinstance(v, str)}
    return replace(song, **texts)


def follows_the_rule(track: Track | None, entries: Sequence[Entry]) -> bool:
    out = Cut.shortened(message(track, entries))
    entries = entries[:1000]
    if len(message(track, entries).encode()) >= MIB:
        track, entries = track and cut(track), [cut(entry) for entry in entries]
    kept = len(json.loads(out)["state"]["queue"]["items"])
    return (
        out == message(track, entries[:kept])
        and len(out.encode()) < MIB
        and (
            kept == len(entries)
            or len(message(track, entries[: kept + 1]).encode()) >= MIB
        )
    )


def broken(snapshots: dict[str, Songs]) -> list[str]:
    return [name for name, songs in snapshots.items() if not follows_the_rule(*songs)]


def test_a_huge_text_is_cut_in_any_field_of_the_track_or_of_an_entry() -> None:
    huge = Track("mock:now", HUGE)
    snapshots: dict[str, Songs] = {
        "the title of the track, with no entry": (huge, []),
        "the title of the track, with 100 entries": (huge, SHORT[:100]),
        "the title of the track, with an entry too many": (huge, SHORT),
        "each text of the track": (all_huge(NOW), SHORT[:2]),
        "each text of an entry": (NOW, [all_huge(SHORT[0])]),
        "the channel of the track, with long titles beside it": (
            replace(NOW, title=LONG, channel=HUGE, duration=180.5),
            queued(["Next", LONG, "Last"]),
        ),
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
        "an entry too many": (NOW, SHORT),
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
