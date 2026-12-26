from ritmelli.audio.effects import DrawWaveform, PlayQuickSound
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.on_audio_found import MOST, audio_found
from ritmelli.features.playback.state import PlaybackState, QuickSound
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

R2 = Record("r2", "Horn", 5.0, None, None, None, "")
R3 = Record("r3", "Siren", 200.0, None, None, None, "", quick=True)


def found(record: str, /) -> AudioFound:
    return AudioFound(FindAudio(record), f"memory:shelf:{record}")


def test_a_quick_sound_by_hand_plays_up_to_120_s_unless_the_app_closes() -> None:
    start = State().put(LibraryState(shelf=(R2, R3)))
    on_top = PlaybackState(on_top=(QuickSound("shelf:r3", "Siren", 0),), next_play=1)
    sound = PlayQuickSound("memory:shelf:r3", 120.0, "shelf:r3")
    assert audio_found(start, found("r3")) == Outcome(
        start.put(on_top), effects=(sound,)
    )
    closing = start.put(WindowState(closing=True))
    assert audio_found(closing, found("r3")) == Outcome(closing)


def test_a_quick_sound_past_the_most_takes_the_oldest_off_the_top() -> None:
    most = int(MOST)
    full = tuple(QuickSound(f"shelf:o{n}", f"O{n}", n) for n in range(1, most + 1))
    deck = PlaybackState(on_top=full, next_play=most + 1)
    start = State().put(LibraryState(shelf=(R2,))).put(deck)
    horn = QuickSound("shelf:r2", "Horn", most + 1)
    on_top = PlaybackState(on_top=(*full[1:], horn), next_play=most + 2)
    sound = PlayQuickSound("memory:shelf:r2", 15.0, "shelf:r2")
    assert audio_found(start, found("r2")) == Outcome(
        start.put(on_top), effects=(sound,)
    )


def test_each_play_of_one_sound_is_a_new_entry_on_top_also_past_the_most() -> None:
    state = State().put(LibraryState(shelf=(R2,)))
    tops: list[tuple[QuickSound, ...]] = []
    plays = range(int(MOST) + 1)
    for _ in plays:
        state = audio_found(state, found("r2")).state
        tops.append(state[PlaybackState].on_top)
    horn = tuple(QuickSound("shelf:r2", "Horn", play) for play in plays)
    assert tops[1] == horn[:2]
    assert tops[-2] == horn[:-1]
    assert tops[-1] == horn[1:]


def test_a_file_found_for_the_waveform_is_drawn_in_the_lane_it_was_found_in() -> None:
    for lane in ("playback.waveform.desk", "playback.waveform.phone"):
        wanted = AudioFound(FindAudio("r2", lane=lane), "memory:shelf:r2")
        draw = DrawWaveform("memory:shelf:r2", lane=lane)
        assert audio_found(State(), wanted) == Outcome(State(), reply_on=draw), lane
