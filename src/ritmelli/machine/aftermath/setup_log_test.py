import json
from pathlib import Path

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath.mic_setup_test import told
from ritmelli.machine.mic_setup_result_test import TEXT
from ritmelli.reports.allowlist_test import SECRETS

LOG = "instalador-1.23.4.log"
VOICES = "voices: not downloaded: "
FOLDER = "unprotected folder: "
EXITS = "mic filter: the setup exits with "
NO_VOICES = ("setup.voices_not_downloaded", dict[str, int]())
UNPROTECTED = ("setup.unprotected_folder", dict[str, int]())
FAILED = ("setup.mic_filter_failed", {"exit": 9})
INSTALLER = Path(__file__).parents[4] / "installer"


def log(*messages: str, began: str = "00.123") -> bytes:
    """The log of a setup as Inno Setup writes it, with the lines after the first of a
    message indented."""
    each = ("Log opened. (Time zone: UTC-03:00)", *messages)
    indented = [message.replace("\n", "\n" + " " * 26) for message in each]
    lines = "".join(f"2026-12-26 13:31:{began}   {line}\r\n" for line in indented)
    return lines.encode("utf-8-sig")


def named(name: object = LOG, **others: object) -> bytes:
    return json.dumps({"erro": TEXT, "nova": SECRETS, "log": name, **others}).encode()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    made = tmp_path / "atualizacao"
    made.mkdir()
    return made


def test_each_line_of_ours_is_told_once_and_without_what_comes_after_it(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    """The state names the log for months, and a silent setup writes that the folder is
    unprotected twice."""
    written = [text + TEXT for text in (VOICES, FOLDER, FOLDER)]
    (folder / LOG).write_bytes(log(*written, f"{EXITS}9", "Log closed."))
    assert told(tmp_path, recorded, named()) == [NO_VOICES, UNPROTECTED, FAILED]
    for state in (named(quando="later"), None, named()):
        assert told(tmp_path, recorded, state) == []
    scripts = "".join(each.read_text("utf-8-sig") for each in INSTALLER.glob("*.iss"))
    ours = (VOICES, FOLDER, EXITS)
    assert [text for text in ours if f"Log('{text}' + " not in scripts] == []


def test_a_line_that_only_holds_the_text_of_ours_tells_nothing(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    numbers = [f"{EXITS}{number}" for number in ("", "x", "9 x", "9x", "-1")]
    whole = log(f"aparelhos: {VOICES}x", f"Error:\n{VOICES}x\n{FOLDER}x", *numbers)
    bare = f"{VOICES}x\r\n{FOLDER}x\r\n{EXITS}9\r\n"
    (folder / LOG).write_bytes(whole + bare.encode())
    assert told(tmp_path, recorded, named()) == []


def test_a_log_goes_on_where_the_last_read_stopped_and_a_second_setup_begins_it_again(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    huge = "x" * (64 << 10)
    whole, voices = log(huge, VOICES, f"{EXITS}9"), len(log(huge, VOICES))
    seen: list[object] = []
    for size in (0, 9, voices - 1, voices, len(whole) - 1, len(whole)):
        (folder / LOG).write_bytes(whole[:size])
        seen.append(told(tmp_path, recorded, named()))
    assert seen == [[], [], [], [NO_VOICES], [], [FAILED]]
    (folder / LOG).write_bytes(log(FOLDER, huge, huge, began="00.124"))
    assert told(tmp_path, recorded, named()) == [UNPROTECTED]


def test_a_name_that_is_not_the_one_of_a_setup_log_reads_nothing(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    """Each one is there to read, in the folder or out of it. The right one is not."""
    (folder / "sub").mkdir()
    wide = "instalador-1.23.\N{FULLWIDTH DIGIT FOUR}.log"
    folders = (rf"..\{LOG}", f"../{LOG}", rf"sub\{LOG}", f"sub/{LOG}")
    others = (f"x{LOG}", f"{LOG}.txt", "instalador-1.23.log", "instalador-1.23.4-log")
    names = (*folders, *others, wide, str(tmp_path / LOG))
    for name in names:
        (folder / name).write_bytes(log(VOICES))
    for name in (*names, *SECRETS, LOG, "", None, 5, [LOG]):
        assert (told(tmp_path, recorded, named(name)), name) == ([], name)
    (folder / LOG).write_bytes(log(VOICES))
    assert told(tmp_path, recorded, named()) == [NO_VOICES]


def test_a_damaged_state_is_told_by_its_own_reader_and_names_no_log(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    (folder / LOG).write_bytes(log(VOICES))
    full = named() + b" " * ((256 << 10) - len(named()))
    for damaged in (named()[:-9], full + b" "):
        assert {*told(tmp_path, recorded, damaged)} == {("app", "aftermath.updater")}
    assert told(tmp_path, recorded, full) == [NO_VOICES]
