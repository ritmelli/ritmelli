from pathlib import Path

import parameter_only_tests_pass as rule
import pytest
from parameter_only_tests_pass_test import hits

RESAMPLE = 'def resample(rate: str = "44k") -> None:\n    ...\n\n\nresample("48k")\n'


def test_a_text_with_a_letter_after_a_digit_is_a_value_and_not_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = rule.SAY.format(rule.WHO[0], "rate", "resample", "'48k'")
    found = hits(tmp_path, {"src/ritmelli/audio/resample.py": RESAMPLE}, monkeypatch)
    assert found == [f"src/ritmelli/audio/resample.py:1: {said}"]
