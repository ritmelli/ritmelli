import re
import shlex
from pathlib import Path

import pytest

from ritmelli import app
from ritmelli.transports import run

ISS = Path(__file__).with_name("ritmelli.iss")
SCHEME = r"Software\Classes\ritmelli"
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
    assert command == {**kept, **in_command, "ValueData": command["ValueData"]}


@pytest.mark.parametrize(
    ("folder", "invite"),
    [
        (r"C:\Program Files\Ritmelli", "saturday-0123456789abcdef"),
        (r"D:\Ritmelli-2", "AZaz09_-" * 8),
    ],
)
def test_a_click_on_the_session_link_reaches_the_app_with_its_invite(
    folder: str, invite: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    offered: list[str | None] = []

    def opened(given: str | None, /) -> int:
        offered.append(given)
        return 0

    monkeypatch.setattr(run, "opened", opened)
    command = registry()[-1]["ValueData"].replace("{app}", folder)
    clicked = command.replace("%1", f"ritmelli://session/{invite}")
    program, *args = shlex.split(clicked)
    assert program == rf"{folder}\ritmelli.exe"
    assert (app.main(args), offered) == (0, [invite])
