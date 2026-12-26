import sys
from pathlib import Path

import pytest

from ritmelli.machine.modules import public_name


def test_only_what_the_recipe_froze_and_what_windows_brings_is_public(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    names = ("AUDIOSES.DLL", "directml.dll", "VOZ.dll", "python312.dll", "Secreto.dll")
    of_windows = ["audioses.dll", None, None, None, None]
    assert [public_name(each) for each in names] == of_windows
    shipped = tmp_path / "_internal"
    shipped.mkdir()
    (shipped / "Secreto.dll").touch()
    torn = b"DirectML.dll\r\npython3\xff2.dll\r\nvoz.dll"
    (shipped / "modules.txt").write_bytes(torn)
    public = ["audioses.dll", "directml.dll", "voz.dll", None, None]
    assert [public_name(each) for each in names] == public
