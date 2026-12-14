import json
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from queue import SimpleQueue

import pytest

import ritmelli.features
from ritmelli.audio.effects import SendVoicePreset, VoicePresetTaken
from ritmelli.audio.messages import Load, MusicGain
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import SoundStarted
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.state import VoiceSoundStarted, VoiceState
from ritmelli.kernel import Effect, Emit, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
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
    run.served(0).close()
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
    running = run.served(0)
    try:
        posted(f"127.0.0.1:{running.port}", "play", {"id": "fixture0007"})
        assert sound.loaded.wait(1)
    finally:
        running.close()
    loads = [each for each in sound.calls if isinstance(each, Load)]
    assert (sound.calls[0], len(loads), asked_to_save) == (MusicGain(0.3), 1, [])
    assert capsys.readouterr().out == "sound started at music level 0.3\n"


def test_sound_start_clears_idle_preset_and_keeps_an_asked_voice_effect(
    request: pytest.FixtureRequest,
) -> None:
    registry = discover(ritmelli.features)
    sent: SimpleQueue[SendVoicePreset] = SimpleQueue()

    def hold(effect: SendVoicePreset, _emit: Emit, /) -> None:
        sent.put(effect)

    made = executors("mock", EFFECT_PACKAGES)
    held = {**made, SendVoicePreset: made[SendVoicePreset]._replace(run=hold)}

    idle = started(request, Keeper(registry, held, State()))
    idle.post(SoundStarted())
    idle.post(VoiceSoundStarted())
    cleared = sent.get(timeout=1)
    idle.post(VoicePresetTaken(cleared, 0, "none"))
    idle.stop()

    voice = VoiceState(effects=options())
    busy = started(request, Keeper(registry, held, State().put(voice)))
    reply = busy.submit("voice_effect", {"id": "eco"}, Role.PC, "")
    asked = sent.get(timeout=1)
    busy.post(SoundStarted())
    busy.post(VoiceSoundStarted())
    busy.submit("volume", {"level": 0.5}, Role.PC, "").result(1)
    assert sent.empty()
    busy.post(VoicePresetTaken(asked, 0, "none"))
    assert reply.result(1).error is None
    now = busy.snapshot().state[VoiceState]
    busy.stop()
    assert (cleared, now.effect, now.asked) == (
        SendVoicePreset(b"", b"", lane="voice.preset"),
        "eco",
        None,
    )
