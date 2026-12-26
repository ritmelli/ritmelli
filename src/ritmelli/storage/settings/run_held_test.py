import json
from pathlib import Path

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.settings import run_unopened_test as unopened
from ritmelli.storage.settings.run_unopened_test import beside, opened, save

MIC = "devices.chosen_mic"
HEADPHONES = "devices.chosen_headphones"
CHOSEN: dict[str, Json] = {MIC: "Usb mic", HEADPHONES: "Headset", "mix.volume": 0.2}
WHOLE = json.dumps({"version": 1, "values": CHOSEN}).encode()


def test_a_file_let_go_within_the_wait_opens_and_is_saved_with_no_mark_and_no_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused, waits = unopened.holding(monkeypatch)
    refused[:] = [tmp_path / "new" / "library" / "config.json"]
    opened(tmp_path / "new")
    save("mix.volume", 0.3)
    assert (refused, waits) == ([], [])
    path = unopened.planted(tmp_path, WHOLE)
    refused[:] = [path] * 99
    assert opened(tmp_path) == ((), 0.2, True)
    refused[:] = [path] * 99
    save("mix.volume", 0.3)

    assert (waits, beside(path)) == ([0.01] * 198, {})
    values = {**CHOSEN, "mix.volume": 0.3}
    assert disk.read(path) == {"version": 1, "values": values}


def test_a_file_refused_the_whole_time_is_never_written_over_and_is_waited_for_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused, waits = unopened.holding(monkeypatch)
    path = unopened.planted(tmp_path, WHOLE)
    refused[:] = [path] * 202
    assert opened(tmp_path)[0] == unopened.MARKED
    for level in (0.3, 0.4, 0.5):
        with pytest.raises(PermissionError):
            save("mix.volume", level)
    assert (refused, len(waits)) == ([], 198)
    assert (path.read_bytes(), beside(path)) == (WHOLE, {})
    save(MIC, "Desk mic")
    save(HEADPHONES, "default")
    refused[:] = [path] * 99
    save("mix.volume", 0.6)

    assert beside(path) == {"settings.unopened-1.json": WHOLE}
    values = {MIC: "Desk mic", HEADPHONES: "default", "mix.volume": 0.6}
    assert disk.read(path) == {"version": 1, "values": values}
