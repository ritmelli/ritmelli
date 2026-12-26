from collections.abc import Callable
from typing import Any

import pytest

from ritmelli.sources.youtube import address, client
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart

VIDEO = "abcdefghijk"
OTHER = "kjihgfedcba"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
STREAM = f"https://media.example/{VIDEO}"
INFO = {"url": STREAM, "id": VIDEO}
AUDIO = "bestaudio[protocol^=http]/bestaudio/best"
FORBIDDEN = RuntimeError("HTTP Error 403: Forbidden")
UNAVAILABLE = RuntimeError(f"ERROR: [youtube] {VIDEO}: Video unavailable")


@pytest.fixture(autouse=True)
def slept(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    pauses: list[float] = []
    monkeypatch.setattr(address, "breaker", address.breaker)
    monkeypatch.setattr(address, "sleep", pauses.append)
    plant_music(monkeypatch, FakeMusic("visitor-1", {}))
    return pauses


def test_the_fast_stream_of_a_video_also_of_a_link_with_a_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linked = f"{WATCH}&list=PLabcdefghijk"
    listed = "https://www.youtube.com/playlist?list=PLabcdefghijk"
    video = {"id": VIDEO, "url": STREAM, "duration": 213, "title": "Paper Moons"}
    other = {"id": OTHER, "url": "https://media.example/other"}
    thumb = f"https://i.ytimg.com/vi/{VIDEO}/mqdefault.jpg"

    def by_list(options: dict[str, Any]) -> object:
        return video if options.get("noplaylist") else {"entries": [other, video]}

    made = plant_youtube_dl(
        monkeypatch, {linked: by_list, listed: {"entries": [video, other]}}
    )
    resolved = [address.resolve(linked), address.resolve(listed)]
    found = {"stream": STREAM, "id": VIDEO, "duration": 213, "title": "Paper Moons"}
    assert resolved == [found | {"channel": None, "thumb": thumb}] * 2
    youtube = {
        "player_client": ["visionos"],
        "player_skip": ["webpage", "configs", "initial_data", "js"],
        "skip": ["hls"],
        "visitor_data": ["visitor-1"],
    }
    fast = client.options() | {
        "noplaylist": True,
        "playlist_items": "1",
        "skip_download": True,
        "format": AUDIO,
        "extractor_args": {"youtube": youtube},
        "compat_opts": set[str](),
    }
    assert [(fake.options, fake.downloaded) for fake in made] == [(fast, [])]


def test_a_duration_of_0_is_none_and_the_uploader_names_a_missing_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def usual(info: dict[str, Any]) -> Callable[[dict[str, Any]], object]:
        return lambda options: INFO if "extractor_args" in options else info

    monkeypatch.setattr(address, "breaker", int(address.TRIP))
    given = {"url": STREAM, "id": "1234567890", "duration": 0, "uploader": "Vale"}
    named = given | {"channel": "Lumen Vale"}
    other = f"https://www.youtube.com/watch?v={OTHER}"
    plant_youtube_dl(monkeypatch, {WATCH: usual(given), other: usual(named)})
    found = {"stream": STREAM, "id": "1234567890", "duration": None, "title": None}
    assert [address.resolve(video) for video in (VIDEO, OTHER)] == [
        found | {"channel": "Vale", "thumb": None},
        found | {"channel": "Lumen Vale", "thumb": None},
    ]


def test_the_usual_stream_answers_a_failed_fast_one_and_two_in_a_row_turn_it_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fast_fails(options: dict[str, Any]) -> object:
        return FORBIDDEN if "extractor_args" in options else INFO

    videos = [f"abcdefghij{n}" for n in range(5)]
    links = [f"https://www.youtube.com/watch?v={video}" for video in videos]
    infos = dict(
        zip(links, [fast_fails, INFO, fast_fails, fast_fails, INFO], strict=True)
    )
    made = plant_youtube_dl(monkeypatch, infos)
    assert [address.resolve(video)["stream"] for video in videos] == [STREAM] * 5
    assert [fake.asked for fake in made] == [links[:4], [links[0], *links[2:]]]


def test_not_a_bot_turns_the_fast_stream_off_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def not_a_bot(options: dict[str, Any]) -> object:
        bot = RuntimeError("Sign in to confirm you're not a bot")
        return bot if "extractor_args" in options else UNAVAILABLE

    other = f"https://www.youtube.com/watch?v={OTHER}"
    made = plant_youtube_dl(monkeypatch, {WATCH: not_a_bot, other: INFO})
    with pytest.raises(RuntimeError, match="Video unavailable"):
        address.resolve(VIDEO)
    assert address.resolve(OTHER)["stream"] == STREAM
    assert [fake.asked for fake in made] == [[WATCH], [WATCH, other]]


def test_a_video_error_on_both_streams_stops_and_keeps_the_fast_one_on(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    aged = RuntimeError("Sign in to confirm your age")
    other = f"https://www.youtube.com/watch?v={OTHER}"
    made = plant_youtube_dl(monkeypatch, {WATCH: aged, other: INFO})
    for _ in range(2):
        with pytest.raises(RuntimeError, match="confirm your age"):
            address.resolve(VIDEO)
    assert address.resolve(OTHER)["stream"] == STREAM
    assert [fake.asked for fake in made] == [[WATCH, WATCH, other], [WATCH, WATCH]]
    assert slept == []
    answers = iter([FORBIDDEN, FORBIDDEN, aged, aged, FORBIDDEN, aged])

    def answer(_: dict[str, Any]) -> object:
        return next(answers)

    plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in (1, 2)))
    plant_youtube_dl(monkeypatch, {WATCH: answer})
    for failures_in_a_row in (1, 2):
        with pytest.raises(RuntimeError, match="confirm your age"):
            address.resolve(VIDEO)
        assert address.breaker == failures_in_a_row


def test_three_attempts_a_second_apart_each_after_a_failure_with_new_clients(
    monkeypatch: pytest.MonkeyPatch, slept: list[float]
) -> None:
    def fails(options: dict[str, Any]) -> object:
        if "extractor_args" in options:
            return UNAVAILABLE
        return FORBIDDEN if options["format"] == AUDIO else {"id": VIDEO}

    plant_music(monkeypatch, *(FakeMusic(f"visitor-{n}", {}) for n in range(1, 4)))
    made = plant_youtube_dl(monkeypatch, {WATCH: fails})
    with pytest.raises(RuntimeError, match="didn't give an audio address"):
        address.resolve(VIDEO)
    assert slept == [1.0, 1.0]
    fast = [fake.options.get("extractor_args", {"youtube": {}}) for fake in made]
    visitors = [each["youtube"].get("visitor_data") for each in fast]
    assert visitors == [["visitor-1"], None, ["visitor-2"], None, None]
    formats = [fake.options["format"] for fake in made]
    assert formats == [AUDIO, AUDIO, AUDIO, AUDIO, "bestaudio/best"]
