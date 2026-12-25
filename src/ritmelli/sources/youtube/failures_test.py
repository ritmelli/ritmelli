import json
from typing import Any, NoReturn

import pytest
from yt_dlp.version import __version__

from ritmelli.sources.youtube import failures, similar, warm
from ritmelli.sources.youtube.address_test import FORBIDDEN, UNAVAILABLE
from ritmelli.sources.youtube.attested_test import NOT_A_BOT
from ritmelli.sources.youtube.fakes_test import FakeMusic, plant_music, plant_youtube_dl
from ritmelli.sources.youtube.fakes_test import attested_apart as attested_apart
from ritmelli.sources.youtube.similar_test import (
    MIX,
    SEED,
    from_mix,
    mix_entry,
    plant_radio,
    radio_track,
)
from ritmelli.sources.youtube.source_test import asked

type Told = list[dict[str, Any]]

SEARCH = "busca secreta"
SECRETS = (SEED, SEARCH, "Nome Secreto", "dQw4w9WgXcQ")
CARRIED = f"{SEED} {SEARCH}: Nome Secreto, https://youtu.be/dQw4w9WgXcQ"
RELEASE = int("".join(filter(str.isdigit, __version__)))
PLACES = ("similar", "songs", "channel", "warm")
MIXED = {"entries": [mix_entry("cdefghijkl0", 200.0)]}
FOUND = [from_mix("cdefghijkl0", 200.0)]


def fail_everywhere(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def fails() -> NoReturn:
        raise error

    answers: dict[str, dict[str, Any]] = {
        "radio": {SEED: error},
        "suggestions": {SEARCH: error},
        "search": {SEARCH: []},
        "song": {SEED: error},
    }
    plant_music(monkeypatch, FakeMusic("visitor-1", answers))
    plant_youtube_dl(monkeypatch, {MIX: MIXED})
    monkeypatch.setattr(warm, "warm", fails)
    window = {"count": 7, "shortest": 60.0, "longest": 600.0}
    assert asked("similar", {"target": SEED, **window}) == FOUND
    assert asked("songs", {"text": SEARCH, "count": 1}) == []
    assert asked("channel", {"target": SEED}) is None
    assert asked("warm", {}) is None


def test_a_failure_is_a_bot_check_a_limit_the_video_or_another_one() -> None:
    held = (
        f"ERROR: [youtube] {SEED}: Video unavailable. This content isn't available, try"
        " again later. The current session has been rate-limited by YouTube for up to an"
        " hour."
    )
    answer = "{'title': 'Private Video'}"
    misread = KeyError(f"Unable to find 'tabs' using path ['tabs'] on {answer}")
    raised = [NOT_A_BOT, RuntimeError(held), UNAVAILABLE, FORBIDDEN, misread]
    kinds = ["bot", "limit", "video", "other", "other"]
    assert [failures.kind(error) for error in raised] == kinds


def test_each_place_tells_a_refusal_under_its_own_code_with_no_fault(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    fail_everywhere(monkeypatch, RuntimeError(f"{NOT_A_BOT} {CARRIED}"))
    assert [(told["kind"], told["code"]) for told in recorded] == [
        ("reason", f"youtube.{place}_bot") for place in PLACES
    ]
    version = {"yt_dlp": RELEASE}
    numbers = [version | {"recovered": True}, version, version, version]
    assert [told["numbers"] for told in recorded] == numbers
    assert not [secret for secret in SECRETS if secret in json.dumps(recorded)]


def test_with_no_network_each_place_leaves_a_fault_not_worth_a_report(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    offline = f"Failed to resolve 'music.youtube.com' ([Errno 11001]) {CARRIED}"
    fail_everywhere(monkeypatch, ConnectionError(offline))
    codes = [told["code"] for told in recorded if told["kind"] == "reason"]
    assert codes == [f"youtube.{place}_other" for place in PLACES]
    faults = [told for told in recorded if told["kind"] == "fault"]
    places = [(told["where"], told["opens"]) for told in faults]
    assert places == [(place, False) for place in PLACES]
    assert not [secret for secret in SECRETS if secret in json.dumps(recorded)]


def test_a_radio_track_with_no_id_is_a_fault_of_ours_that_the_mix_no_longer_hides(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    track = radio_track("bcdefghijk0", "3:06", None)
    del track["videoId"]
    plant_radio(monkeypatch, {"tracks": [track]})
    plant_youtube_dl(monkeypatch, {MIX: MIXED})
    assert similar.find(SEED, 7, 60.0, 600.0) == FOUND
    [reason, fault] = recorded
    assert reason["code"] == "youtube.similar_other"
    assert (fault["where"], fault["opens"]) == ("similar", True)
    assert fault["fault"]["frames"][-1]["file"] == "sources/youtube/similar.py"


def test_a_failed_radio_is_recovered_only_by_a_mix_that_gives_a_track(
    monkeypatch: pytest.MonkeyPatch, recorded: Told
) -> None:
    def found(radio: object, mix: object) -> object:
        plant_radio(monkeypatch, radio)
        plant_youtube_dl(monkeypatch, {MIX: mix})
        return similar.find(SEED, 7, 60.0, 600.0)

    assert found({"tracks": []}, MIXED) == FOUND
    assert recorded == []
    assert found(NOT_A_BOT, MIXED) == FOUND
    assert found(NOT_A_BOT, {"entries": []}) == []
    with pytest.raises(RuntimeError) as failed:
        found(NOT_A_BOT, UNAVAILABLE)
    assert failed.value is UNAVAILABLE
    recovered = [told["numbers"]["recovered"] for told in recorded]
    assert recovered == [True, False, False]
