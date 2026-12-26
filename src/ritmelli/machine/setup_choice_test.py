from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Iterator
from datetime import datetime

import pytest

from ritmelli.machine.setup_choice import Refusal, refusal

if sys.platform == "win32":
    import winreg

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the Windows registry")

KEY = r"SOFTWARE\Ritmelli"


@pytest.fixture
def hklm(
    real_registry: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[winreg.HKEYType]:
    """An empty key of its own under HKCU, which the code under test takes for HKLM."""
    path = rf"Software\ritmelli-setup-test-{os.getpid()}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as root:
        monkeypatch.setattr(winreg, "HKEY_LOCAL_MACHINE", root)
        yield root
    for each in (rf"{path}\{KEY}", rf"{path}\SOFTWARE", path):
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, each)


@pytest.mark.parametrize(
    ("kind", "choice", "refused"),
    [
        ("REG_DWORD", 0, Refusal("1", None)),
        ("REG_DWORD", 1, None),
        ("REG_SZ", "0", None),
        ("REG_DWORD", 7, None),
    ],
)
def test_only_the_dword_0_is_a_refusal_and_with_no_version_it_is_of_the_first_text(
    kind: str, choice: int | str, refused: Refusal | None, hklm: winreg.HKEYType
) -> None:
    with winreg.CreateKey(hklm, KEY) as key:
        winreg.SetValueEx(key, "Metricas", 0, getattr(winreg, kind), choice)
    assert refusal() == refused


def test_a_setup_that_never_asked_left_no_refusal(hklm: winreg.HKEYType) -> None:
    assert refusal() is None
    winreg.CreateKey(hklm, KEY).Close()
    assert refusal() is None


def test_a_refusal_brings_the_version_of_its_text_and_when_and_only_windows_has_one(
    hklm: winreg.HKEYType, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = "2026-04-03 10:20:30"
    with winreg.CreateKey(hklm, KEY) as key:
        winreg.SetValueEx(key, "Metricas", 0, winreg.REG_DWORD, 0)
        winreg.SetValueEx(key, "MetricasVersao", 0, winreg.REG_DWORD, 2)
        assert refusal() == Refusal("2", None)
        winreg.SetValueEx(key, "MetricasVersao", 0, winreg.REG_DWORD, 3)
        winreg.SetValueEx(key, "MetricasQuando", 0, winreg.REG_SZ, at)
        assert refusal() == Refusal("3", datetime.fromisoformat(at).astimezone())
        winreg.SetValueEx(key, "MetricasQuando", 0, winreg.REG_DWORD, 3)
        assert refusal() == Refusal("3", None)
    monkeypatch.setattr(sys, "platform", "linux")
    assert refusal() is None
