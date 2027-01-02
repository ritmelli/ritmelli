import json
from collections.abc import Callable
from pathlib import Path

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.mix.state import MixState
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings, SaveTurned
from ritmelli.storage.settings import run

SLICES = (AutoplayState, MixState, VoiceState)


def test_the_old_file_alone_gives_each_choice_to_its_slice_and_writes_nothing(
    tmp_path: Path,
) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    old = library / "config.json"
    old.write_text(
        json.dumps({"vol": 0.7, "mon_vol": 0.5, "voice_mon_vol": 0.9}, indent=1)
    )
    before = old.read_bytes()

    state, notes = run.opened(tmp_path / "Ritmelli", SLICES, State())

    assert notes == ()
    assert state[VoiceState] == VoiceState(monitor_volume=0.9)
    assert state[MixState] == MixState(volume=0.7, monitor_volume=0.5)
    assert [path.name for path in library.iterdir()] == ["config.json"]
    assert old.read_bytes() == before


def test_the_new_file_wins_by_name_and_the_old_one_gives_the_rest(
    tmp_path: Path,
) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    old = library / "config.json"
    old.write_text(json.dumps({"vol": 0.7, "auto": False}, indent=1))
    before = old.read_bytes()
    new: Json = {"version": 1, "values": {"mix.volume": 0.3}}
    (library / "settings.json").write_text(json.dumps(new))

    state, notes = run.opened(tmp_path / "Ritmelli", SLICES, State())

    assert notes == ()
    assert (state[MixState].volume, state[AutoplayState].on) == (0.3, False)
    assert old.read_bytes() == before


def test_a_value_that_does_not_fit_and_a_name_with_no_slice_are_noted_and_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "VERSION", 2)
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    old = library / "config.json"
    old.write_bytes(b'{"vol": 0.7')
    new = library / "settings.json"
    kept: dict[str, Json] = {"mix.volume": "alto", "mix.gone": 1}
    new.write_text(json.dumps({"version": 1, "values": kept, "later": [1]}))

    state, notes = run.opened(tmp_path / "Ritmelli", SLICES, State())
    events: list[Event] = []
    run.save_settings(SaveSettings("autoplay.on", False), events.append)

    assert notes == (
        (
            "library/config.json is unreadable (Expecting ',' delimiter: line 1 column 12"
            " (char 11)): none of its choices come in this run, and it is kept as it is"
        ),
        (
            'setting mix.volume: The argument volume cannot be "alto".'
            " It is left out of the state, and the file keeps it."
        ),
        (
            "setting mix.gone: no slice has this field."
            " It is left out of the state, and the file keeps it."
        ),
    )
    assert state[MixState] == MixState()
    assert disk.read(new) == {
        "version": 2,
        "values": {**kept, "autoplay.on": False},
        "later": [1],
    }
    assert (events, old.read_bytes()) == ([], b'{"vol": 0.7')


def test_a_saved_setting_comes_back_and_a_failed_save_reaches_the_file_with_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "Ritmelli"
    written: list[Path] = []
    rewrite = disk.rewrite

    def full_once(path: Path, made: Callable[[], bytes], wait: float, /) -> None:
        written.append(path)
        if len(written) == 1:
            raise OSError(28, "No space left on device")
        rewrite(path, made, wait)

    monkeypatch.setattr(disk, "rewrite", full_once)

    _, notes = run.opened(folder, SLICES, State())
    created = folder.exists()
    events: list[Event] = []
    with pytest.raises(OSError, match="No space left"):
        run.save_settings(SaveSettings("mix.volume", 0.3), events.append)
    run.save_settings(SaveSettings("autoplay.on", False), events.append)
    state, again = run.opened(folder, SLICES, State())

    assert (notes, created, again) == ((), False, ())
    assert events == [SaveTurned("library/settings.json", e) for e in (True, False)]
    assert (state[MixState].volume, state[AutoplayState].on) == (0.3, False)
    assert [path.name for path in (folder / "library").iterdir()] == ["settings.json"]


def test_an_unknown_name_a_value_that_does_not_fit_and_a_save_before_opening_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "memory", [])
    events: list[Event] = []
    with pytest.raises(RuntimeError) as early:
        run.save_settings(SaveSettings("mix.volume", 0.3), events.append)
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    old = library / "config.json"
    old.write_bytes(b'["vol", 0.7]')
    new = library / "settings.json"
    new.write_bytes(b'{"version": 1, "values": {"mix.volume": 0.5}}')

    _, [note] = run.opened(tmp_path / "Ritmelli", SLICES, State())
    with pytest.raises(ValueError) as unknown:
        run.save_settings(SaveSettings("x", 1.0), events.append)
    with pytest.raises(ValueError) as misfit:
        run.save_settings(SaveSettings("mix.volume", "alto"), events.append)

    assert str(early.value) == (
        "storage is not opened: SaveSettings came before storage.settings.run.opened"
    )
    assert note == (
        "library/config.json is unreadable (it is not a JSON object):"
        " none of its choices come in this run, and it is kept as it is"
    )
    assert str(unknown.value) == (
        "SaveSettings('x'): no slice has the field x."
        " Name it <feature>.<field>, as in catalog/."
    )
    assert str(misfit.value) == 'mix.volume: The argument volume cannot be "alto".'
    assert new.read_bytes() == b'{"version": 1, "values": {"mix.volume": 0.5}}'
    assert old.read_bytes() == b'["vol", 0.7]'


def test_a_settings_file_of_version_2_or_with_no_values_object_is_blocked(
    tmp_path: Path,
) -> None:
    library = tmp_path / "Ritmelli" / "library"
    library.mkdir(parents=True)
    old = library / "config.json"
    old.write_text(json.dumps({"vol": 0.7}, indent=1))
    before = old.read_bytes()
    new = library / "settings.json"
    newer = b'{"version": 2, "values": {"mix.volume": 0.3}}'
    new.write_bytes(newer)

    state, [newer_note] = run.opened(tmp_path / "Ritmelli", SLICES, State())
    events: list[Event] = []
    with pytest.raises(RuntimeError) as blocked:
        run.save_settings(SaveSettings("mix.volume", 0.5), events.append)
    kept = new.read_bytes()
    new.write_bytes(b'{"version": 1, "values": ["mix.volume", 0.3]}')
    _, [listed_note] = run.opened(tmp_path / "Ritmelli", SLICES, State())

    assert newer_note == (
        "library/settings.json is blocked (its version 2 is newer than 1):"
        " none of its settings come in this run, and none is saved"
    )
    assert state[MixState].volume == 0.7
    assert str(blocked.value) == (
        "library/settings.json is blocked in this run"
        " (its version 2 is newer than 1): no setting is saved"
    )
    assert listed_note == (
        "library/settings.json is blocked (its values is not a dict):"
        " none of its settings come in this run, and none is saved"
    )
    assert (kept, old.read_bytes()) == (newer, before)
