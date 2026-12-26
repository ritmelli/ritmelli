import pytest

from ritmelli.ports.process.stdout import say


def test_each_line_goes_out_at_once_and_in_ascii(
    capfd: pytest.CaptureFixture[str],
) -> None:
    say("linked")
    assert capfd.readouterr() == ("linked\n", "")
    say(" error card Placa \u00e9 \U0001f3b5")
    assert capfd.readouterr() == (" error card Placa \\xe9 \\U0001f3b5\n", "")
