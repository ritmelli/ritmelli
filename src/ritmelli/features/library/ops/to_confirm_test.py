from dataclasses import replace

from ritmelli.features.library.ops.to_confirm import to_confirm
from ritmelli.features.library.state import Record

VIDEO = "private-keY"
OLD = Record("r1", "One", 200.0, VIDEO, None, "Tide Band", "2000-01-01T00:00:00")


def _asked(*channels: str | None) -> list[str | None]:
    return [to_confirm(replace(OLD, channel=channel)) for channel in channels]


def test_a_record_with_the_name_of_a_channel_asks_for_its_own_video() -> None:
    assert to_confirm(OLD) == f"youtube:{VIDEO}"
    capital = ("TIDE", "deadMau5", "Émile", "Mr. Tide")
    names = (*capital, "tide band", "tide\u00a0band", "tide - Topic", "tide and vale")
    assert _asked(*names) == [f"youtube:{VIDEO}"] * len(names)


def test_a_channel_that_can_be_an_address_is_never_asked_about() -> None:
    marks = ("Tide / Band", "Tide: Band", "Tide @ Band", "Tide \\ Band", "Nas:8080")
    dots = ("127.0.0.1", "nas.local", "Example.com", " Nas.local ", "Nas.")
    no_capital = ("localhost", " nas ", "xn--80arifdv", "2130706433", "émile", "音楽")
    more = ("my-nas2", "\u01c5tide", None, "", "  ", "\t")
    hosts = (*marks, *dots, *no_capital, *more)
    assert _asked(*hosts) == [None] * len(hosts)


def test_a_sure_record_and_an_id_not_of_a_video_are_never_asked_about() -> None:
    names = ("", "private-ke", "private keY", "my.demo.one")
    ids = (None, *names, f"{VIDEO}s", f"{VIDEO}\n", f"{VIDEO}~9af717e1")
    others = [to_confirm(replace(OLD, youtube_id=each)) for each in ids]
    assert others == [None] * len(ids)
    assert to_confirm(replace(OLD, from_youtube=True)) is None
    assert to_confirm(replace(OLD, id=VIDEO, title=VIDEO, youtube_id=None)) is None
    assert to_confirm(replace(OLD, channel=None, album_artist="Tide Band")) is None
