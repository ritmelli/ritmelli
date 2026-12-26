import shutil
from pathlib import Path

import pytest

import ritmelli.features
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.library.state import LibraryState, Record, Tempo, VideoLoudness
from ritmelli.features.mix.state import MixState
from ritmelli.features.pairing.state import PairingState, Phone
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.voice.state import VoiceState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Role
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.state import visible
from ritmelli.sources.effects import AlbumTrack
from ritmelli.storage.legacy import folder
from ritmelli.storage.start import load

FIXTURES = Path(__file__).with_name("legacy") / "fixtures"
REGISTRY = discover(ritmelli.features)
HASH = "5ed165843af4bcce319be85f499ff5dd389f1673904b8509a75e27b82274cee0"
MIC = "Microfone (Áudio USB inventado)"
TEN = AlbumTrack(
    "youtube:fixture0011", "Canção inventada dez", "Banda Inventada", None, 238
)
LOOKED_UP = (
    VideoAlbumTrack("youtube:fixture0010", TEN),
    VideoAlbumTrack("youtube:fixture0012", None),
    VideoAlbumTrack(
        "youtube:fixture0013",
        AlbumTrack("youtube:fixture0014", "Faixa inventada treze", None, None, None),
    ),
)
MEASURED = (
    VideoLoudness("youtube:fixture0008", -10.4),
    VideoLoudness("youtube:fixture0010", -7.9),
    VideoLoudness("youtube:fixture0013", -12.0),
)
ANALYZED = (
    VideoTempo("youtube:fixture0008", Tempo(98.0, None)),
    VideoTempo("youtube:fixture0010", Tempo(120.47, 121.03)),
    VideoTempo("youtube:fixture0012", Tempo(None, None)),
)


@pytest.mark.parametrize("beside", [[], ["Ritmelli/logs"]])
def test_a_v041_folder_under_vitrola_opens_with_its_records_choices_and_phone(
    beside: list[str], tmp_path: Path
) -> None:
    shutil.copytree(FIXTURES / "v0.4.1", tmp_path, dirs_exist_ok=True)
    for name in beside:
        (tmp_path / name).mkdir(parents=True)
    before = {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")}

    found = folder.found(tmp_path)
    state, notes = load(REGISTRY.slices, found)

    assert (found, notes) == (tmp_path / "Vitrola", ())
    assert state[LibraryState].shelf == (
        Record(
            "fixture0001",
            "Canção inventada um (Clipe Oficial)",
            214,
            "fixture0001",
            "https://lh3.googleusercontent.com/fixture0001=w544-h544",
            "Canal Inventado",
            "2026-11-19T21:07:33",
            last_position=83.4,
            plays=7,
            quick=True,
            album_title="Canção inventada um",
            album_artist="Banda Inventada",
            video_thumb="https://i.ytimg.com/vi/fixture0001/mqdefault.jpg",
            cover_looked_up=True,
        ),
        Record(
            "fixture0002",
            "Música de teste dois",
            187,
            "fixture0002",
            "https://i.ytimg.com/vi/fixture0002/mqdefault.jpg",
            "Outro Canal Inventado",
            "2026-11-20T09:41:02",
        ),
    )
    assert (state[MixState], state[VoiceState], state[DevicesState]) == (
        MixState(volume=0.45, monitor_volume=0.6, monitor=True),
        VoiceState(monitor_volume=0.8),
        DevicesState(chosen_mic=MIC, chosen_headphones="default"),
    )
    assert (state[AutoplayState], state[WindowState], state[TelemetryState]) == (
        AutoplayState(on=False),
        WindowState(welcome_seen=True),
        TelemetryState(choice="off", text_version="1"),
    )
    assert state[PairingState].phones == (
        Phone(
            "fixture0009",
            "Android · Chrome",
            "2026-11-19T22:03:41",
            "2026-11-20T23:15:08",
            HASH,
        ),
    )
    assert {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")} == before


def test_a_v070_folder_opens_with_its_records_its_13_choices_and_the_phone_key_hash(
    tmp_path: Path,
) -> None:
    shutil.copytree(FIXTURES / "v0.7.0", tmp_path, dirs_exist_ok=True)
    before = {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")}

    found = folder.found(tmp_path)
    state, notes = load(REGISTRY.slices, found)

    assert (found, notes) == (tmp_path / "Ritmelli", ())
    assert state[LibraryState].shelf == (
        Record(
            "fixture0007",
            "Ação e reação (Lyric Video)",
            229,
            "fixture0007",
            "https://lh3.googleusercontent.com/fixture0007=w544-h544",
            "Canal Inventado",
            "2026-11-28T20:15:09",
            last_position=30.5,
            plays=5,
            quick=True,
            lufs=-13.1,
            album_title="Ação e reação",
            album_artist="Grupo Inventado",
            video_thumb="https://i.ytimg.com/vi/fixture0007/mqdefault.jpg",
            cover_looked_up=True,
        ),
        Record(
            "fixture0008",
            "Sertanejo fictício oito",
            195,
            "fixture0008",
            "https://i.ytimg.com/vi/fixture0008/mqdefault.jpg",
            "Outro Canal Inventado",
            "2026-11-29T22:48:51",
            tempo=Tempo(98.0, None),
        ),
    )
    assert state[LibraryState].loudness == MEASURED
    assert (state[MixState], state[VoiceState], state[DevicesState]) == (
        MixState(volume=0.6, monitor_volume=0.5, monitor=True, auto_level=True),
        VoiceState(monitor_volume=0.8, pedal_voice="high", speaker_hz=112.4),
        DevicesState(
            chosen_mic=MIC, chosen_headphones="Fones de ouvido (Áudio USB inventado)"
        ),
    )
    assert (state[AutoplayState], state[WindowState], state[TelemetryState]) == (
        AutoplayState(on=True, analyzed=ANALYZED, looked_up=LOOKED_UP),
        WindowState(welcome_seen=True),
        TelemetryState(choice="on", text_version="2"),
    )
    assert state[PairingState].phones == (
        Phone(
            "fixture0009",
            "Android · Chrome",
            "2026-11-19T22:03:41",
            "2026-11-30T19:26:04",
            HASH,
        ),
    )
    assert {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")} == before


def test_a_cut_old_shelf_gives_its_note_between_the_others_and_the_rest_opens(
    tmp_path: Path,
) -> None:
    shutil.copytree(FIXTURES / "v0.7.0", tmp_path, dirs_exist_ok=True)
    old = tmp_path / "Ritmelli" / "library" / "library.json"
    old.write_bytes(old.read_bytes()[:430])
    phones = old.with_name("celulares.json")
    phones.write_bytes(phones.read_bytes()[:-1] + b", 0]")
    old.with_name("settings.json").write_bytes(
        b'{"version": 1, "values": {"mix.gone": 1}}'
    )
    old.with_name("sonoridades.json").write_bytes(b"[]")
    old.with_name("andamentos.json").write_bytes(b"[]")
    before = {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")}

    state, notes = load(REGISTRY.slices, tmp_path / "Ritmelli")

    assert notes == (
        (
            "setting mix.gone: no slice has this field."
            " It is left out of the state, and the file keeps it."
        ),
        (
            "library/library.json does not open: Unterminated string starting at:"
            " line 15 column 18 (char 399). None of its records come in this run,"
            " and it is kept as it is"
        ),
        "library/celulares.json: left out 1 of 2 items, which are not phones",
        (
            "library/sonoridades.json does not open (it is not a JSON object): none"
            " of its loudness measures come in this run, and it is kept as it is"
        ),
        (
            "library/andamentos.json does not open (it is not a JSON object): none"
            " of its tempos come in this run, and it is kept as it is"
        ),
    )
    assert state[LibraryState].shelf == ()
    assert state[TelemetryState] == TelemetryState(choice="on", text_version="2")
    assert [phone.id for phone in state[PairingState].phones] == ["fixture0009"]
    assert {p: p.is_file() and p.read_bytes() for p in tmp_path.rglob("*")} == before


def test_a_cut_settings_file_and_a_cut_shelf_file_are_both_marked(
    tmp_path: Path,
) -> None:
    library = tmp_path / "library"
    library.mkdir()
    for name in ("settings.json", "shelf.json"):
        (library / name).write_bytes(b'{"version": 1')

    state, _ = load(REGISTRY.slices, tmp_path)

    marked = ("library/settings.json", "library/shelf.json")
    assert state[LibraryState].unread == marked


def test_the_keeper_starts_with_the_loaded_state_and_the_phone_sees_the_shelf(
    tmp_path: Path,
) -> None:
    shutil.copytree(FIXTURES / "v0.7.0", tmp_path, dirs_exist_ok=True)
    start = load(REGISTRY.slices, folder.found(tmp_path))

    keeper = Keeper(REGISTRY, executors("mock", EFFECT_PACKAGES), start.state)
    keeper.start()
    seen = visible(keeper.snapshot().state, Role.PHONE)["library"]["shelf"]
    keeper.stop()

    assert seen == start.state[LibraryState].shelf != ()
