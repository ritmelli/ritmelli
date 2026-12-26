import re
from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath.readers import Opening, Stopped, readers
from ritmelli.machine.aftermath.start_test import opened
from ritmelli.machine.installed_test import MICFX
from ritmelli.reports.allowlist_test import SECRETS

SOURCE = MICFX.read_text("utf-8")
CALLS = re.findall(r'\bLog\("([^"]*)"([^;]*)', re.sub(r'"\s*\n\s*"', "", SOURCE))
NAMES = re.findall(r'(?:\bLogFormato\(|\}\}, )("[^"]*")', SOURCE)
[LINE] = re.findall(r'"(%02d:[^"]*)\\r\\n"', SOURCE)
ENTRY = "LockForProcess entrada"
HOST_ENTRY = "hospedeiro LockForProcess entrada"


def said(start: str, *values: object) -> bytes:
    """The line that the filter of this clone writes with its one format that starts so.
    A text goes in only as that call has it, or as the name of a step or of a mode."""
    [(form, call)] = [each for each in CALLS if each[0].startswith(start)]
    texts = [f'"{each}"' for each in values if isinstance(each, str)]
    assert [each for each in texts if each not in call and each not in NAMES] == []
    return f"{LINE % (14, 3, 11, 204, 4321, form % values)}\r\n".encode()


def named(microphone: str) -> bytes:
    """The line of a microphone that went well, with its identifier."""
    line = said("Initialize", 72, "nosso", "RAW", "?", 0x5EC2E7, "")
    return line.replace(b"?", microphone.encode())


def told(app: Path, recorded: Told, *lines: bytes) -> list[tuple[str, object]]:
    """The filter writes the lines, and the app opens, reads once and closes."""
    log = app / "microfone" / "log" / "micfx.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as file:
        file.writelines(lines)
    recorded.clear()
    opened(app, None)
    return [(each["code"], each["numbers"]) for each in recorded]


def test_each_failure_the_filter_writes_is_counted_with_its_number(
    tmp_path: Path, recorded: Told
) -> None:
    """The lines come from the formats of micfx.cpp, so a change there in what the
    reader looks for fails. A digit that the disk damaged stops nothing."""
    assert SOURCE.count("microfone %s (%08x)") == SOURCE.count("efeito %s (%u KB)") == 2
    assert told(tmp_path, recorded, said("CreateFileMapping", 5)) == []
    failures = [
        said("carregada"),
        said("CreateFileMapping", 5).replace(b" 5", b" 05"),
        said("CreateFileMapping", 8),
        said("Initialize", 72, "nosso", "RAW", "?", 0, ""),
        said("LockForProcess: ", 2, 48e3, "SEM", -1, "sinc", 1, 1, 9, "SEM MEMORIA", 0),
        said("%s: hr=0x%08lx (", ENTRY, 0x80000000),
        said("%s: hr=0x%08lx formato", HOST_ENTRY, 0x88890008, 3, 2, 4, 32, 48e3),
        said("hospedeiro %d: o fabricante", 0, 0xC1, 0x80040154),
        said("hospedeiro %d: sem", 0, 0),
        said("hospedeiro %d Initialize", 0, 80, "RAW", "?", 0, 0xFFFFFFFF),
        said(
            "hospedeiro %d LockForProcess",
            *(0, "NAO (saida nao e float32)", 2, 48e3, "SEM", -1, "SEM MEMORIA", 0),
        ),
        said("CreateInstance: hr", 0xD0000022, 0xC1),
    ]
    assert told(tmp_path, recorded, *failures) == [
        ("filter.no_ring", {"count": 2, "winerror": 8}),
        ("filter.unknown_microphone", {"count": 2}),
        ("filter.locked_without_ring", {"count": 2}),
        ("filter.no_effect_memory", {"count": 2}),
        ("filter.lock_failed", {"count": 2, "winerror": 0x88890008}),
        ("filter.vendor_effect_missing", {"count": 2, "winerror": 0x80040154}),
        ("filter.vendor_effect_failed", {"count": 1, "winerror": 0xFFFFFFFF}),
        ("filter.no_music_format", {"count": 1}),
        ("filter.not_created", {"count": 1, "winerror": 0xD0000022}),
        ("filter.loaded", {"count": 1}),
    ]


def test_a_line_of_what_went_well_counts_nothing_and_no_text_of_the_log_is_told(
    tmp_path: Path, recorded: Told
) -> None:
    secrets = ("{0.0.1.00000000}.{5ec2e700-0000-4000-8000-000000000001}", *SECRETS)
    well = [
        *map(named, secrets),
        said("%s: hr=0x%08lx (", ENTRY, 0x7FFFFFFF),
        said("%s: hr=0x%08lx (", "hospedeiro LockForProcess saida", 0x80070057),
        said("hospedeiro %d Initialize", 0, 80, "RAW", "?", 0, 0).replace(b"?", b"{}"),
        said("hospedeiro %d LockForProcess", 0, "sim", 2, 48e3, "ok", 0, "ok", 5),
        said("CreateInstance: hr", 0, 0xC1),
    ]
    assert told(tmp_path, recorded) == []
    lost = said("CreateFileMapping", 5)
    assert told(tmp_path, recorded, *well, lost) == [
        ("filter.no_ring", {"count": 1, "winerror": 5})
    ]
    kept = (tmp_path / "data/logs/aftermath.json").read_text("utf-8")
    assert '"filter_log"' in kept
    assert not [each for each in secrets if each in f"{recorded}{kept}"]


def test_the_log_is_read_on_from_its_copy_once_it_starts_again(
    tmp_path: Path, recorded: Told
) -> None:
    log, line = tmp_path / "microfone" / "log" / "micfx.log", said("carregada")
    assert told(tmp_path, recorded, line) == []
    with log.open("ab") as file:
        file.write(line)
    log.replace(log.with_name("micfx.log.1"))
    assert told(tmp_path, recorded, line, line) == [("filter.loaded", {"count": 3})]
    assert told(tmp_path, recorded) == []


def test_the_app_that_closes_in_the_middle_tells_nothing_and_counts_it_all_later(
    tmp_path: Path, recorded: Told
) -> None:
    assert told(tmp_path, recorded) == []
    line, closes = said("carregada"), Event()
    (tmp_path / "microfone/log/micfx.log").write_bytes(line)
    closes.set()
    with pytest.raises(Stopped):
        readers["filter_log"](Opening(tmp_path, closes), [])
    assert recorded == []
    assert told(tmp_path, recorded, *[line] * 499) == []
    [_, pause, _] = opened(tmp_path, None, None)
    assert pause is not None and 0 < pause < 0.01
    assert [each["numbers"] for each in recorded] == [{"count": 500}]
