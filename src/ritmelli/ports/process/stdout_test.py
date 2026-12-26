import sys
from pathlib import Path

import pytest

from ritmelli.ports.process.stdout import say


def test_each_line_goes_out_at_once_and_in_ascii(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    with out.open("w", encoding="utf-8") as held:
        monkeypatch.setattr(sys, "stdout", held)
        say(" error card Placa \u00e9 \U0001f3b5")
        assert out.read_bytes() == b" error card Placa \\xe9 \\U0001f3b5\n"
