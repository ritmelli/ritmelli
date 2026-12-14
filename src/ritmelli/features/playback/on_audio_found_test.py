from ritmelli.audio.effects import DrawWaveform, PlayQuickSound
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.on_audio_found import audio_found
from ritmelli.features.playback.state import PlaybackState, QuickSound
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

R2 = Record("r2", "Horn", 5.0, None, None, None, "")
R3 = Record("r3", "Siren", 200.0, None, None, None, "", quick=True)


def found(record: str, /) -> AudioFound:
    return AudioFound(FindAudio(record), f"memory:shelf:{record}")


def test_a_record_in_the_quick_sounds_by_hand_plays_on_top_up_to_120_s() -> None:
    start = State().put(LibraryState(shelf=(R2, R3)))
    on_top = PlaybackState(on_top=(QuickSound("shelf:r3", "Siren"),))
    sound = PlayQuickSound("memory:shelf:r3", 120.0, "shelf:r3")
    assert audio_found(start, found("r3")) == Outcome(
        start.put(on_top), effects=(sound,)
    )


def test_the_ninth_quick_sound_takes_the_oldest_off_the_top() -> None:
    eight = tuple(QuickSound(f"shelf:o{n}", f"O{n}") for n in range(1, 9))
    start = State().put(LibraryState(shelf=(R2,))).put(PlaybackState(on_top=eight))
    on_top = PlaybackState(on_top=(*eight[1:], QuickSound("shelf:r2", "Horn")))
    sound = PlayQuickSound("memory:shelf:r2", 15.0, "shelf:r2")
    assert audio_found(start, found("r2")) == Outcome(
        start.put(on_top), effects=(sound,)
    )


def test_a_file_found_for_the_waveform_is_drawn_in_the_lane_it_was_found_in() -> None:
    for lane in ("playback.waveform.desk", "playback.waveform.phone"):
        wanted = AudioFound(FindAudio("r2", lane=lane), "memory:shelf:r2")
        draw = DrawWaveform("memory:shelf:r2", lane=lane)
        assert audio_found(State(), wanted) == Outcome(State(), reply_on=draw), lane
