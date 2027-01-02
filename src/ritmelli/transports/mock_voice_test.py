import io
import json
import re
import sys
import warnings
from contextlib import suppress
from http.client import HTTPConnection, HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.features.pairing.ops.hashed import hashed
from ritmelli.features.voice.ops.options import options
from ritmelli.kernel.keeper import Keeper, UnawaitedEffect
from ritmelli.transports import mock
from ritmelli.transports.http_local import COOKIE
from ritmelli.transports.mock_test import asked, first_state, sent
from ritmelli.transports.screen import ui_folder

PEDAL = {"voice": {"pedal": {"voices": ["deep", "high"]}}}
BROWSER_EVENTS = {"open", "error"}
LISTENER = re.compile(r"""source\.addEventListener\(\s*["']([^"']+)["']""")
PHONE = {
    "id": "p1",
    "name": "",
    "since": "",
    "seen": "",
    "key_hash": hashed("key"),
}
TRACK = {"ref": "mock:one", "title": "One", "duration": 200.0}
ANCHORED = {
    "pairing": {"phones": [PHONE]},
    "playback": {
        "track": TRACK,
        "status": "playing",
        "anchor": {"frame": 480, "seconds": 12.5},
    },
}


def page_events() -> set[str]:
    source = (ui_folder() / "src" / "transports" / "local.js").read_text("utf-8")
    return set(LISTENER.findall(source)) - BROWSER_EVENTS


def next_event(stream: HTTPResponse, /) -> tuple[str, Any] | None:
    name, data = "", ""
    while line := stream.readline():
        text = line.decode("utf-8")
        if text == "\n":
            return name, json.loads(data)
        if text.startswith("event: "):
            name = text.removeprefix("event: ").strip()
        elif text.startswith("data: "):
            data = text.removeprefix("data: ").strip()
    return None


@pytest.mark.parametrize(
    ("seed", "after", "delay"),
    [({}, [], None), (PEDAL, ["voice-changer"], 380.0)],
)
def test_the_alien_stays_and_the_pedal_comes_last_only_when_the_seed_brings_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed: Any,
    after: list[str],
    delay: float | None,
) -> None:
    file = tmp_path / "seed.json"
    file.write_text(json.dumps(seed), "utf-8")
    pipe = io.BytesIO()
    seen: list[Any] = []

    def talk() -> str:
        pc = json.loads(pipe.getvalue())["pc"].removeprefix("http://")
        seen.append(first_state(pc)["voice"]["effects"])
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main(["--seed", str(file)]) == 0
    [listed] = seen
    delays = {each["id"]: each["latency_ms"] for each in listed}
    assert [each["id"] for each in listed] == [*(e.id for e in options()), *after]
    assert ("alien" in delays, delays.get("voice-changer")) == (True, delay)


def test_the_mock_stream_sends_every_event_the_page_listens_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps(ANCHORED), "utf-8")
    pipe = io.BytesIO()
    seen: dict[str, Any] = {}

    def talk() -> str:
        ports = json.loads(pipe.getvalue())
        pc = ports["pc"].removeprefix("http://")
        public = ports["public"].removeprefix("http://")
        pc_stream = asked(pc, "GET", "/api/events")
        with suppress(TimeoutError):
            while "meter" not in seen and (event := next_event(pc_stream)) is not None:
                seen[event[0]] = event[1]
        pc_stream.close()
        phone_stream = asked(
            public, "GET", "/api/events", headers={"Cookie": f"{COOKIE}=key"}
        )
        for _ in range(2):
            if (event := next_event(phone_stream)) is not None:
                seen.setdefault(event[0], event[1])
        sent(HTTPConnection(pc, timeout=1), "disconnect", {"id": "p1"}, {})
        while (event := next_event(phone_stream)) is not None:
            seen[event[0]] = event[1]
        phone_stream.close()
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main(["--seed", str(seed)]) == 0
    assert seen.keys() == page_events()
    assert seen["meter"] == {
        "frame": 480,
        "seconds": 12.5,
        "aired": 480,
        "out_seconds": 0.0,
        "track": 0.0,
        "mic": 0.0,
        "out": 0.0,
        "ring": True,
        "readers": 1,
        "headroom_min_ms": None,
        "dry_outs": 0,
        "lap_max_ms": 0.0,
    }


def test_the_mock_meter_defaults_to_zero_without_an_anchor_and_follows_a_seek(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = tmp_path / "seed.json"
    seed.write_text(
        json.dumps({"playback": {"track": TRACK, "status": "playing"}}), "utf-8"
    )
    pipe = io.BytesIO()
    meters: list[dict[str, Any]] = []

    def talk() -> str:
        pc = json.loads(pipe.getvalue())["pc"].removeprefix("http://")
        stream = asked(pc, "GET", "/api/events")
        while len(meters) < 1 and (event := next_event(stream)) is not None:
            if event[0] == "meter":
                meters.append(event[1])
        sent(HTTPConnection(pc, timeout=1), "seek", {"seconds": 30.0}, {})
        while (event := next_event(stream)) is not None:
            if event[0] == "meter" and event[1]["seconds"] == 30.0:
                meters.append(event[1])
                break
        stream.close()
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main(["--seed", str(seed)]) == 0
    assert [(each["frame"], each["seconds"], each["aired"]) for each in meters] == [
        (0, 0.0, 0),
        (0, 30.0, 0),
    ]


def test_mock_turns_only_unawaited_effect_warnings_into_errors_on_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_stop = Keeper.stop
    checked: list[bool] = []

    def stop(keeper: Keeper) -> None:
        warnings.warn("other", UserWarning, stacklevel=1)
        with pytest.raises(UnawaitedEffect):
            warnings.warn("missed", UnawaitedEffect, stacklevel=1)
        checked.append(True)
        real_stop(keeper)

    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda: ""))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert mock.main([]) == 0
        warnings.warn("after", UnawaitedEffect, stacklevel=1)
    assert checked == [True]
