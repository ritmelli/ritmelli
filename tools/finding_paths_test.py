import ctypes
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import finding
import pytest
from finding_test import FakeGh

FOLDERS = {
    r"C:\Users\someone": "~",
    "C:/Users/someone/Desktop/my clone/": "",
    "C:/Users/someone/Desktop/my clone": "",
    r"C:\Users\someone\AppData\Local\Temp": "<tmp>",
    "/home/someone": "~",
}


@pytest.mark.parametrize(
    ("command", "output", "shown"),
    [
        (
            r'cd "C:\Users\someone\Desktop\my clone" && uv run pytest tools',
            r"C:\Users\someone\Desktop\my clone\tools\a_test.py:3: AssertionError",
            "$ uv run pytest tools\ntools\\a_test.py:3: AssertionError",
        ),
        (
            "cd C:/Users/someone/probe; python C:/Users/someone/probe/run.py",
            r"c:\users\SOMEONE\probe\out.txt",
            "$ python ~/probe/run.py\n~\\probe\\out.txt",
        ),
        (
            r'cd "C:\Users\someone\AppData\Local\Temp\run-1234"; python probe.py',
            r"E   AssertionError: 'C:\\Users\\someone\\AppData\\Local\\Temp\\run-1234'",
            "$ python probe.py\nE   AssertionError: '<tmp>\\\\run-1234'",
        ),
        (
            "uv run ruff check --select E501",
            "/home/someone/a.py:3:89: E501\n",
            "$ uv run ruff check --select E501\n~/a.py:3:89: E501",
        ),
    ],
)
def test_a_note_shows_no_folder_of_the_machine(
    command: str, output: str, shown: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(finding, "machine_folders", lambda: FOLDERS)
    assert finding.cleaned(command, output) == shown


def test_a_dry_run_prints_the_occurrence_with_no_folder_of_this_machine(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The home folder ends the output. The output fits in LIMIT only once each
    folder shows as its stand-in, so a cut before the cleaning drops or cuts it."""
    root, temp, home = Path(__file__).parents[1], tempfile.gettempdir(), Path.home()
    shown = ["src/a.py:3:89: E501", "<tmp>/a.txt", "rootdir: , configfile: pytest.ini"]
    pad = "." * (finding.LIMIT - len("\n".join([*shown, "", "~/a.txt"])))
    output = tmp_path / "ruff.txt"
    lines = [
        f"{root}/src/a.py:3:89: E501",
        f"{temp}/a.txt",
        f"rootdir: {root}, configfile: pytest.ini",
        pad,
        f"{home}/a.txt",
    ]
    output.write_bytes("\n".join(lines).encode())
    fields = {
        "name": "long-line",
        "kind": "rule",
        "pr": "7",
        "file": "src/a.py",
        "line": "3",
        "command": f'cd "{root}" && uv run ruff check',
        "output-file": str(output),
    }
    argv = [part for key, value in fields.items() for part in (f"--{key}", value)]
    assert finding.main(["record", *argv, "--dry-run"], FakeGh()) == 0
    assert capsys.readouterr().out == (
        "would ensure labels finding, promote, rule-missed\n"
        "would create issue finding: long-line\n"
        "<!-- occurrence pr=7 file=src/a.py line=3 kind=rule -->\n"
        "Found in #7 at `src/a.py:3` (rule):\n\n"
        "```\n$ uv run ruff check\n" + "\n".join([*shown, pad, "~/a.txt"]) + "\n```\n"
    )


@pytest.mark.skipif(sys.platform != "win32", reason="an 8.3 form of Windows")
def test_on_windows_alone_the_home_folder_in_its_8_3_form_shows_as_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = str(Path.home())
    size = ctypes.windll.kernel32.GetShortPathNameW(home, None, 0)
    given = ctypes.create_unicode_buffer(size)
    ctypes.windll.kernel32.GetShortPathNameW(home, given, size)
    if given.value == home:
        pytest.skip("the home folder has no 8.3 form on this machine")
    shown = finding.cleaned("python a.py", f"{given.value}\\a.txt")
    assert shown == "$ python a.py\n~\\a.txt"
    monkeypatch.setattr(finding, "sys", SimpleNamespace(platform="linux"))
    assert given.value not in finding.machine_folders()
