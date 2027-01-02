import json
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from ritmelli.audio.effects import DeckEnded
from ritmelli.audio.messages import Load, MusicGain
from ritmelli.features.devices.state import DevicesState
from ritmelli.health.ends_test import LOAD, left
from ritmelli.kernel import Effect, Emit
from ritmelli.kernel.effect import Executor
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.sources import children
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_data_test import V070, posted
from ritmelli.transports.run_test import cold, quiet

LAYOUT = Path(__file__).parents[3] / "filter" / "abi" / "ring.layout.json"
MIC = {"devices.chosen_mic": "Usb Mic"}


def saved(tmp_path: Path, values: Mapping[str, object], /) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True, exist_ok=True)
    settings = {"version": 1, "values": values}
    (library / "settings.json").write_text(json.dumps(settings), "utf-8")


@pytest.mark.parametrize(
    ("values", "on_path", "mic", "headphones"),
    [
        ({}, True, "default", "default"),
        (
            {**MIC, "devices.chosen_headphones": "Desk phones"},
            False,
            "Usb Mic",
            "Desk phones",
        ),
        ({**MIC, "devices.chosen_headphones": ""}, True, "Usb Mic", None),
    ],
)
def test_the_sound_starts_on_the_devices_of_the_start_and_logs_in_the_data_folder(
    values: dict[str, str],
    on_path: bool,
    mic: str,
    headphones: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ffmpeg = tmp_path / "bin" / "ffmpeg.exe"
    found = {"ffmpeg": str(ffmpeg)} if on_path else {}
    saved(tmp_path, values)
    monkeypatch.setattr(shutil, "which", found.get)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    sound = quiet(monkeypatch, [])
    run.served(0, None).close()
    program = ffmpeg if on_path else Path("ffmpeg")
    logs = tmp_path / "Ritmelli" / "logs"
    m1_log, journal = logs / "m1.jsonl", logs / "passagens"
    assert sound.setups == [
        SoundSetup(mic, headphones, program, LAYOUT, m1_log, None, journal)
    ]


def test_the_exe_gives_the_sound_the_ffmpeg_the_ring_layout_and_the_model_it_carries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    setup = run.sound_setup(DevicesState(), tmp_path / "Ritmelli")
    internal = tmp_path / "_internal"
    model = internal / "models" / "downbeat.onnx"
    model.parent.mkdir(parents=True)
    model.touch()
    shipped = run.sound_setup(DevicesState(), tmp_path / "Ritmelli").downbeat
    assert (setup.ffmpeg, setup.layout, setup.downbeat, shipped) == (
        internal / "bin" / "ffmpeg.exe",
        internal / "microfone" / "ring.layout.json",
        None,
        model,
    )


def test_the_music_level_of_the_start_comes_before_a_record_asked_and_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copytree(V070, tmp_path, dirs_exist_ok=True)
    saved(tmp_path, {"mix.volume": 0.3})
    asked_to_save: list[Effect] = []
    real_mixed = run.mixed_executors

    def save(effect: SaveSettings, _emit: Emit, /) -> None:
        asked_to_save.append(effect)

    def mixed() -> dict[type[Effect], Executor]:
        made = real_mixed()
        return {**made, SaveSettings: made[SaveSettings]._replace(run=save)}

    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    monkeypatch.setattr(run, "mixed_executors", mixed)
    sound = quiet(monkeypatch, [])
    running = run.served(0, None)
    try:
        posted(f"127.0.0.1:{running.port}", "play", {"id": "fixture0007"})
        assert sound.loaded.wait(1)
    finally:
        running.close()
    loads = [each for each in sound.calls if isinstance(each, Load)]
    assert (sound.calls[0], len(loads), asked_to_save) == (MusicGain(0.3), 1, [])
    assert capsys.readouterr().out == "sound started at music level 0.3\n"


def test_an_end_of_the_deck_while_the_app_runs_waits_for_the_watch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    left()
    running = run.served(0, None)
    running.post(DeckEnded(LOAD, 0, 20.0))
    running.close()
    assert [end.seconds for end in left()] == [20.0]
