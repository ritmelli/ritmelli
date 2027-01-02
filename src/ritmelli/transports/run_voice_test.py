import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.kernel.keeper import Keeper
from ritmelli.ports.graphics import run as graphics
from ritmelli.ports.voice_changer import run as voice_changer
from ritmelli.ports.voice_changer import voice_manifest
from ritmelli.ports.voice_changer.voice_manifest import Release, Voice, VoiceManifest
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_sound_test import LAYOUT, saved
from ritmelli.transports.run_test import cold, quiet

VOICES = Path(__file__).parents[3] / "vozes"
MANIFEST = VoiceManifest(
    "ritmelli/voices",
    Release("engine-v1", ()),
    (Voice("deep", Release("deep-v1", ())), Voice("high", Release("high-v1", ()))),
)
FIRST = "engine-v1/meta.json"
MISSING = (
    f"2 of the voice files missing or of another size in {VOICES}, the first {FIRST}"
)
PEDAL_OF = run.pedal_of
Prepared = tuple[Path, Mapping[str, Path], Path]


class Pc:
    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, cards: list[str], missing: list[str]
    ) -> None:
        self.missing = missing
        self.prepared: list[Prepared] = []
        self.started: list[VoiceState] = []
        real_start = Keeper.start

        def start(keeper: Keeper) -> None:
            self.started.append(keeper.snapshot().state[VoiceState])
            real_start(keeper)

        quiet(monkeypatch, [])
        monkeypatch.setattr(run, "pedal_of", PEDAL_OF)
        monkeypatch.setattr(graphics, "cards", lambda: cards)
        monkeypatch.setattr(voice_manifest, "shipped", lambda: MANIFEST)
        monkeypatch.setattr(voice_manifest, "missing", self.lacking)
        monkeypatch.setattr(voice_changer, "prepare", self.prepare)
        monkeypatch.setattr(Keeper, "start", start)

    def lacking(self, _manifest: VoiceManifest, _voices: Path, /) -> list[str]:
        return self.missing

    def prepare(
        self, voice_engine: Path, voices: Mapping[str, Path], layout: Path, /
    ) -> None:
        self.prepared.append((voice_engine, voices, layout))


def of_the_pedal(recorded: list[Any], /) -> list[dict[str, Any]]:
    pedal_off = "voice.pedal_off_"
    told = [each for each in recorded if not callable(each)]
    return [each for each in told if each.get("code", "").startswith(pedal_off)]


@pytest.mark.parametrize(
    ("saved_voice", "saved_hz", "voice", "hz"),
    [("high", 112.4, "high", 112.4), ("gone", 30.0, "deep", None)],
)
def test_with_a_card_and_every_voice_file_the_pedal_comes_next_to_the_alien(
    saved_voice: str,
    saved_hz: float,
    voice: str,
    hz: float | None,
    recorded: list[dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved(tmp_path, {"voice.pedal_voice": saved_voice, "voice.speaker_hz": saved_hz})
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    seen = Pc(monkeypatch, ["A graphics card"], [])
    run.served(0, None).close()
    [started] = seen.started
    late = {each.id: each.latency_ms for each in started.effects}
    assert (late["voice-changer"], "alien" in late) == (380.0, True)
    assert (started.pedal, started.pedal_voice, started.speaker_hz) == (
        Pedal(("deep", "high")),
        voice,
        hz,
    )
    folders = {"deep": VOICES / "deep-v1", "high": VOICES / "high-v1"}
    assert seen.prepared == [(VOICES / "engine-v1", folders, LAYOUT)]
    assert of_the_pedal(recorded) == []


@pytest.mark.parametrize(
    ("cards", "missing", "blocker", "reason"),
    [
        (
            [],
            [],
            "no graphics card for DirectML",
            {"code": "voice.pedal_off_no_card", "numbers": {}},
        ),
        (
            ["A graphics card"],
            [FIRST, "high-v1/voz.json"],
            MISSING,
            {"code": "voice.pedal_off_files", "numbers": {"missing": 2}},
        ),
    ],
    ids=["no card", "two files missing"],
)
def test_with_no_card_or_a_voice_file_missing_no_pedal_is_listed_and_the_log_says_why(
    cards: list[str],
    missing: list[str],
    blocker: str,
    reason: dict[str, Any],
    recorded: list[dict[str, Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    seen = Pc(monkeypatch, cards, missing)
    run.served(0, None).close()
    [started] = seen.started
    ids = [each.id for each in started.effects]
    assert (started.pedal, "voice-changer" in ids) == (None, False)
    assert capsys.readouterr().err == f"voice changer pedal off: {blocker}\n"
    [told] = of_the_pedal(recorded)
    stamp = {"at": told["at"], "up": told["up"], "process": "app"}
    assert told == stamp | {"kind": "reason", "opens": False} | reason


def test_the_exe_looks_for_the_voices_in_the_folder_next_to_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    assert run.voices_folder() == tmp_path / "vozes"


def test_the_close_stops_the_voice_changer_once_before_the_sound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[object] = []
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    monkeypatch.setattr(voice_changer, "stop", lambda: happened.append("stopped"))
    run.served(0, None).close()
    assert happened == ["sound started", "stopped", "sound stopped"]
