import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.transports import mock
from ritmelli.transports.mock_test import first_state

PEDAL = {"voice": {"pedal": {"voices": ["deep", "high"]}}}


@pytest.mark.parametrize(
    ("seed", "count", "after", "delay"),
    [({}, 12, [], None), (PEDAL, 13, ["voice-changer"], 380.0)],
)
def test_the_alien_stays_and_the_pedal_comes_last_only_when_the_seed_brings_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed: Any,
    count: int,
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
    assert (
        len(listed),
        listed[10]["id"],
        [each["id"] for each in listed[12:]],
        delays.get("voice-changer"),
    ) == (count, "alien", after, delay)
