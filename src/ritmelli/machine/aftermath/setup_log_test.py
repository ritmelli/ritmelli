import json
from collections.abc import Callable, Iterator
from itertools import count
from pathlib import Path

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath import readers, start
from ritmelli.machine.aftermath.mic_setup_test import told
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.mic_setup_result_test import TEXT
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.update import run_state

LOG = run_state.LOG.format("10203.40506.70809")
VOICES = "voices: not downloaded: "
FOLDER = "unprotected folder: "
EXITS = "mic filter: the setup exits with "
NO_VOICES = ("setup.voices_not_downloaded", dict[str, int]())
UNPROTECTED = ("setup.unprotected_folder", dict[str, int]())
FAILED = ("setup.mic_filter_failed", {"exit": 9})
INSTALLER = Path(__file__).parents[4] / "installer"


def log(*messages: str, began: str = "00.123") -> bytes:
    """As Inno Setup writes it, with the lines after the first of a message indented."""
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
    """The state names the log for months, and a silent setup tells the folder twice."""
    written = [text + TEXT for text in (VOICES, FOLDER, FOLDER)]
    (folder / LOG).write_bytes(log(*written, f"{EXITS}9", "Log closed."))
    assert told(tmp_path, recorded, named()) == [NO_VOICES, UNPROTECTED, FAILED]
    for state in (named(quando="later"), None, named()):
        assert told(tmp_path, recorded, state) == []
    scripts = "".join(each.read_text("utf-8-sig") for each in INSTALLER.glob("*.iss"))
    assert all(f"\n    Log('{text}' + " in scripts for text in (VOICES, FOLDER, EXITS))


def test_a_line_that_only_holds_the_text_of_ours_tells_nothing(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    inside = f"aparelhos: {log(VOICES).decode().splitlines()[1]}"
    numbers = [f"{EXITS}{number}" for number in ("", "9x")]
    whole = log(inside, f"Error:\n{VOICES}x\n{FOLDER}x", *numbers)
    bare = f"{VOICES}x\r\n{FOLDER}x\r\n{EXITS}9\r\n"
    (folder / LOG).write_bytes(whole + bare.encode())
    assert told(tmp_path, recorded, named()) == []


def test_a_log_that_grows_in_a_read_loses_no_line_and_a_second_setup_begins_it_again(
    folder: Path, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The log has some bytes, and more come after each piece the app reads."""

    def grown(read: Callable[[], bytes], _end: bytes) -> Iterator[bytes]:
        while piece := read():
            (folder / LOG).write_bytes(whole[: next(sizes)])
            yield piece

    monkeypatch.setattr(readers, "iter", grown, raising=False)
    for size, step in ((50, 90), (70, 7)):
        whole = log(VOICES, FOLDER, f"{EXITS}{step}", began=f"{step:06.3f}")
        sizes = count(size, step)
        (folder / LOG).write_bytes(whole[: next(sizes)])
        opened(tmp_path, *[named()] * 30)
    seen = [(each["code"], each["numbers"]) for each in recorded]
    first, second = (("setup.mic_filter_failed", {"exit": n}) for n in (90, 7))
    assert seen == [NO_VOICES, UNPROTECTED, first, NO_VOICES, UNPROTECTED, second]


def test_the_app_that_closes_in_the_middle_of_a_log_tells_nothing_of_it(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    (folder / LOG).write_bytes(log(VOICES, *["x"] * int(readers.SLICE)))
    assert [*opened(tmp_path, named()), *recorded] == [start.FIRST_S, readers.PAUSE_S]


def test_a_name_that_is_not_the_one_of_a_setup_log_reads_nothing(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    (folder / "sub").mkdir()
    short, four = run_state.LOG.format("0.7.0"), "\N{FULLWIDTH DIGIT FOUR}"
    wrong = f"1.2 1.2.3.4 1-2.3 1.2-3 .2.3 1..3 1.2. {four}.2.3 1.{four}.3 1.2.{four}"
    names = [*map(run_state.LOG.format, wrong.split()), f"{LOG}.txt", LOG[:-4] + "-log"]
    names += [f"{at}{LOG}" for at in ("..\\", "../", "sub\\", "sub/", f"{tmp_path}/")]
    for name in (*names, short):
        (folder / name).write_bytes(log(VOICES))
    for name in (*names, LOG, None):
        assert (told(tmp_path, recorded, named(name)), name) == ([], name)
    assert told(tmp_path, recorded, named(short)) == [NO_VOICES]


def test_a_damaged_state_is_told_by_its_own_reader_and_names_no_log(
    folder: Path, tmp_path: Path, recorded: Told
) -> None:
    (folder / LOG).write_bytes(log(VOICES))
    full = named() + b" " * (readers.MOST_BYTES - len(named()))
    for damaged in (named()[:-9], full + b" "):
        assert {*told(tmp_path, recorded, damaged)} == {("app", "aftermath.updater")}
    assert told(tmp_path, recorded, full) == [NO_VOICES]
