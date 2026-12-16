import pytest

from ritmelli.ports.window.corners_test import check_refusal


@pytest.mark.parametrize("case", ["key", "alpha", "grip", "region", "move"])
def test_native_corners(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    check_refusal(monkeypatch, case)
