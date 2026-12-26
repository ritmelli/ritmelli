import pytest

from ritmelli import app
from ritmelli.app_modes_test import stacks as stacks


def test_the_voice_changer_with_no_argument_or_a_json_of_another_form_exits_with_2(
    stacks: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[list[str]] = [[], ["{}"], ["[]"]]
    assert [app.main(["--voice-changer", *more]) for more in asked] == [2, 2, 2]
    usage = (
        "--voice-changer takes the json of voice_engine, voice, speaker_hz and layout"
    )
    assert capsys.readouterr().err == f"{usage}\n" * 3
