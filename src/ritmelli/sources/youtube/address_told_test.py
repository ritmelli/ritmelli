import json
from typing import Any

import pytest

from ritmelli.sources.youtube import address, attested, client
from ritmelli.sources.youtube.address_test import (
    FORBIDDEN,
    INFO,
    STREAM,
    VIDEO,
    WATCH,
)
from ritmelli.sources.youtube.address_test import slept as slept
from ritmelli.sources.youtube.attested_test import NOT_A_BOT, plant
from ritmelli.sources.youtube.failures_test import CARRIED, RELEASE, SECRETS, Told
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.source_test import offline, served

FAST = {"fast": True, "attested": False, "yt_dlp": RELEASE}
TRUSTED = FAST | {"attested": True}
USUAL = FAST | {"fast": False}
GIVEN = "youtube.stream_given"
PRIVATE = RuntimeError(
    f"ERROR: [youtube] {VIDEO}: Private video. If the owner of this video has"
    " granted you access, please sign in."
)


def reasons(recorded: Told) -> list[tuple[str, dict[str, float]]]:
    told = [each for each in recorded if each["kind"] == "reason"]
    streams = [each for each in told if each["code"].startswith("youtube.stream_")]
    return [(each["code"], each["numbers"]) for each in streams]


def faults(recorded: Told) -> list[tuple[str, bool, str]]:
    told = [each for each in recorded if each["kind"] == "fault"]
    return [(each["where"], each["opens"], each["fault"]["type"]) for each in told]


def test_the_fast_stream_is_told_with_the_visitor_it_sent_though_dropped_or_with_none(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    read = attested.visitor

    def dropped_once_read() -> str | None:
        visitor = read()
        plant(None, 0.0)
        return visitor

    monkeypatch.setattr(attested, "visitor", dropped_once_read)
    made = plant_youtube_dl(monkeypatch, {WATCH: INFO})
    assert address.resolve(VIDEO)["stream"] == STREAM
    plant("attested-1", attested.clock())
    assert address.resolve(VIDEO)["stream"] == STREAM
    sent = [each.options["extractor_args"]["youtube"]["visitor_data"] for each in made]
    assert sent == [["visitor-1"], ["attested-1"]]
    plant_music(monkeypatch, FakeMusic("", {}), FakeMusic("", {}))
    with pytest.raises(RuntimeError, match="no YouTube Music visitor id"):
        address.fast_visitor()
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert address.breaker == 1
    given = {"tries": 1, "fast_off": False}
    assert reasons(recorded) == [
        (GIVEN, FAST | given),
        (GIVEN, TRUSTED | given),
        ("youtube.stream_other", FAST | {"times": 1, "recovered": True}),
        (GIVEN, USUAL | given | {"tries": 2}),
    ]


def test_not_a_bot_on_the_fast_stream_is_told_though_the_usual_one_answers(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    def fast_refused(options: dict[str, Any]) -> object:
        return NOT_A_BOT if "extractor_args" in options else INFO

    plant_youtube_dl(monkeypatch, {WATCH: fast_refused})
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert reasons(recorded) == [
        ("youtube.stream_bot", FAST | {"times": 1, "recovered": True}),
        (GIVEN, USUAL | {"tries": 2, "fast_off": False}),
        (GIVEN, USUAL | {"tries": 1, "fast_off": False}),
    ]
    assert faults(recorded) == []


def test_a_visitor_attested_between_two_rounds_is_told_apart_from_the_one_before(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    before: list[tuple[str, bool, str]] = []

    def attested_meanwhile(options: dict[str, Any]) -> object:
        if "extractor_args" in options:
            return FORBIDDEN
        if attested.visitor() is not None:
            before.extend(faults(recorded))
            return INFO
        plant("attested-1", attested.clock())
        return {"url": STREAM}

    plant_youtube_dl(monkeypatch, {WATCH: attested_meanwhile})
    assert address.resolve(VIDEO)["stream"] == STREAM
    failed = {"times": 1, "recovered": True}
    assert reasons(recorded) == [
        ("youtube.stream_other", FAST | failed),
        ("youtube.stream_other", USUAL | failed),
        ("youtube.stream_other", TRUSTED | failed),
        (GIVEN, USUAL | {"tries": 4, "fast_off": False}),
    ]
    told = [("resolve", False, "RuntimeError"), ("resolve", True, "KeyError")]
    assert faults(recorded) == before == told


def test_with_no_network_three_rounds_tell_their_count_and_no_fault_worth_a_report(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    unresolved = ConnectionError(f"Failed to resolve 'www.youtube.com' {CARRIED}")
    plant_youtube_dl(monkeypatch, {WATCH: unresolved})
    monkeypatch.setattr(client, "Music", offline)
    served({"id": 1, "op": "resolve", "target": VIDEO})
    assert reasons(recorded) == [
        ("youtube.stream_other", FAST | {"times": 2, "recovered": False}),
        ("youtube.stream_other", USUAL | {"times": 3, "recovered": False}),
    ]
    assert faults(recorded) == [("resolve", False, "ConnectionError")] * 2
    assert not [secret for secret in SECRETS if secret in json.dumps(recorded)]


def test_a_private_video_is_told_on_both_streams_with_no_fault(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    plant_youtube_dl(monkeypatch, {WATCH: PRIVATE})
    with pytest.raises(RuntimeError):
        address.resolve(VIDEO)
    refused = {"times": 1, "recovered": False}
    assert reasons(recorded) == [
        ("youtube.stream_video", FAST | refused),
        ("youtube.stream_video", USUAL | refused),
    ]
    recorded.clear()
    attested.refuse("visitor-1", False)
    plant_music(monkeypatch, FakeMusic("visitor-2", {}))
    with pytest.raises(RuntimeError):
        address.resolve(VIDEO)
    told = [numbers for _, numbers in reasons(recorded)]
    assert told == [USUAL | refused, FAST | refused]
    assert faults(recorded) == []


def test_an_answer_with_no_id_is_a_fault_of_ours_told_before_the_usual_stream_is_asked(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    before: list[tuple[str, bool, str]] = []

    def fast_misread(options: dict[str, Any]) -> object:
        if "extractor_args" in options:
            return {"url": STREAM}
        before.extend(faults(recorded))
        return INFO

    plant_youtube_dl(monkeypatch, {WATCH: fast_misread})
    assert address.resolve(VIDEO)["stream"] == STREAM
    assert reasons(recorded) == [
        ("youtube.stream_other", FAST | {"times": 1, "recovered": True}),
        (GIVEN, USUAL | {"tries": 2, "fast_off": False}),
    ]
    assert faults(recorded) == before == [("resolve", True, "KeyError")]
    [fault] = [each["fault"] for each in recorded if each["kind"] == "fault"]
    assert fault["frames"][-1]["file"] == "sources/youtube/address.py"
