import re
import shlex
from pathlib import Path

import pytest
from choices_test import in_the_policy, on_the_page

from ritmelli import app
from ritmelli.transports.link_test import opened as opened

ISS = Path(__file__).with_name("ritmelli.iss")
SCHEME = r"Software\Classes\ritmelli"
TITLES = {"pt": "# Sessões do Discord", "en": "# Discord sessions"}
FIELD = re.compile(r'(\w+): ("(?:[^"]|"")*"|[^;]+)')


def registry() -> list[dict[str, str]]:
    """The entries of [Registry], each value without the quotes of Inno Setup."""
    section = ISS.read_text("utf-8-sig").split("\n[Registry]\n")[1].split("\n[")[0]
    return [
        {
            name: value.removeprefix('"').removesuffix('"').replace('""', '"')
            for name, value in FIELD.findall(line)
        }
        for line in section.splitlines()
        if line.startswith("Root")
    ]


def test_each_setup_registers_the_session_link_and_the_uninstaller_removes_it() -> None:
    scheme, protocol, icon, command = registry()
    kept = {"Root": "HKLM", "Subkey": SCHEME, "ValueType": "string"}
    assert scheme == {**kept, "ValueData": "URL:Ritmelli", "Flags": "uninsdeletekey"}
    assert protocol == {**kept, "ValueName": "URL Protocol", "ValueData": ""}
    in_icon = {"Subkey": rf"{SCHEME}\DefaultIcon"}
    assert icon == {**kept, **in_icon, "ValueData": r"{app}\ritmelli.exe,0"}
    in_command = {"Subkey": rf"{SCHEME}\shell\open\command"}
    opens = r'"{app}\ritmelli.exe" --link "%1"'
    assert command == {**kept, **in_command, "ValueData": opens}


def test_a_click_on_the_session_link_reaches_the_app_with_its_invite(
    opened: list[str | None],
) -> None:
    folder, invite = r"D:\My Programs\Ritmelli", "AZaz09_- with a space"
    command = registry()[-1]["ValueData"].replace("{app}", folder)
    clicked = command.replace("%1", f"ritmelli://session/{invite}")
    program, *args = shlex.split(clicked)
    assert program == rf"{folder}\ritmelli.exe"
    assert (app.main(args), opened) == (0, [invite])


@pytest.mark.parametrize("language", TITLES)
def test_the_page_shows_the_whole_section_of_the_sessions(language: str) -> None:
    shown, written = (
        "\n".join(text(language)).partition(TITLES[language])[2].split("\n#")[0]
        for text in (on_the_page, in_the_policy)
    )
    assert shown == written != ""
