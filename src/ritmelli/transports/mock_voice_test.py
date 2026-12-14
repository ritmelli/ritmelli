import io
import json
import sys
import warnings
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.kernel.keeper import Keeper, UnawaitedEffect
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
        "alien" in delays,
        [each["id"] for each in listed[12:]],
        delays.get("voice-changer"),
    ) == (count, True, after, delay)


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
