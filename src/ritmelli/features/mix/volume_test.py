from ritmelli.audio.effects import SetMusicGain
from ritmelli.features.mix.state import MixState
from ritmelli.features.mix.volume import Volume, VolumeSet
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run


def test_a_level_stays_from_0_to_1_and_goes_to_the_music_and_the_settings() -> None:
    silent = MixState(volume=0.0)
    ends = [run(silent, Volume(level=level)).result for level in (1.5, -0.5)]
    assert ends == [VolumeSet(1.0), VolumeSet(0.0)]
    assert run(silent, Volume(level=0.5)) == Outcome(
        State().put(MixState(volume=0.5)),
        effects=(SetMusicGain(0.5), SaveSettings("mix.volume", 0.5)),
        result=VolumeSet(0.5),
    )


def test_a_step_is_a_ratio_heard_near_silence_up_to_1_and_down_to_the_floor() -> None:
    up, down = Volume(step="up"), Volume(step="down")
    ups = [run(MixState(volume=now), up) for now in (0.0, 0.5, 0.9)]
    downs = [run(MixState(volume=now), down) for now in (0.7, 0.035, 0.01, 0.0)]
    levels = [after.state[MixState].volume for after in ups + downs]
    assert levels == [0.05, 0.7, 1.0, 0.5, 0.03, 0.01, 0.0]


def test_with_no_level_and_no_step_it_refuses_and_changes_nothing() -> None:
    assert run(MixState(), Volume()) == Outcome(
        State().put(MixState(volume=0.6)),
        rejected=Rejected("volume.needs_level_or_step"),
    )
