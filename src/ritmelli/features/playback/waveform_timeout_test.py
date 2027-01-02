from ritmelli.features.playback.waveform import Waveform


def test_the_second_of_two_screens_still_gets_a_waveform_drawn_in_104_s() -> None:
    assert Waveform.TIMEOUT > 2 * 104.0
