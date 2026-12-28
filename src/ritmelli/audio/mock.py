from dataclasses import replace

from ritmelli.audio.core.meters import Meter
from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    AwaitWaveform,
    DeckEnded,
    DeckFailed,
    DeckHandedOver,
    DeckMarked,
    DeckMoved,
    DeckPaused,
    DeckResumed,
    DeckStarted,
    DrawWaveform,
    DropTransition,
    DuckMusic,
    GainAimed,
    Grid,
    LoadDeck,
    MarkDeck,
    MuteVoice,
    PauseDeck,
    Plan,
    PlayQuickSound,
    PositionRead,
    PrepareTransition,
    QuickSoundEnded,
    ReadPosition,
    RepeatDeck,
    ResumeDeck,
    SeekDeck,
    SendTestTone,
    SendVoicePreset,
    SetAutoLevel,
    SetMonitor,
    SetMonitorGain,
    SetMusicGain,
    SetVoiceMonitor,
    SetVoiceMonitorGain,
    ShareRawVoice,
    SilenceQuickSounds,
    StopDeck,
    SwapStream,
    ToneSent,
    TransitionEnded,
    TransitionFailed,
    TransitionPlanned,
    VoicePresetTaken,
    WaveformDrawn,
    WaveformFailed,
)
from ritmelli.audio.loudness.meter import gain_db
from ritmelli.kernel import Effect, Emit, runs

gains: dict[str, float] = {}
stops: list[StopDeck] = []
repeats: list[RepeatDeck] = []
sent: list[Effect] = []
prepared: list[PrepareTransition] = []
GRID = Grid(bpm=120.0, period=0.5, phase=0.0, start=0.0, end=20.0)
FADE = Plan(
    beat=False,
    at=0.0,
    start=0.0,
    cross=0.0,
    speed=1.0,
    held=0.0,
    ramp=0.0,
    lift=0.0,
    fade_out=6.0,
    fade_in=6.0,
    hold_out=0.0,
    in_level=1.0,
    full_at=6.0,
    bass=None,
    grid_out=None,
    grid_in=None,
    reason=None,
)
BEAT = replace(FADE, beat=True, grid_out=GRID, grid_in=GRID)


@runs(SetMusicGain, rail="sound")
def set_music_gain(effect: SetMusicGain, _emit: Emit, /) -> None:
    gains["music"] = effect.level


@runs(LoadDeck, rail="sound")
def load_deck(effect: LoadDeck, emit: Emit, /) -> None:
    if effect.stream.endswith(":broken"):
        emit(DeckFailed(effect, "mock stream broken"))
    else:
        emit(DeckStarted(effect, 0, effect.start))
        if effect.lufs is not None:
            emit(GainAimed(effect, gain_db(effect.lufs)))
        if effect.stream.endswith(":ends") and not effect.repeat:
            emit(DeckEnded(effect, 0, effect.start))


@runs(StopDeck, rail="sound")
def stop_deck(effect: StopDeck, _emit: Emit, /) -> None:
    stops.append(effect)


@runs(PauseDeck, rail="sound")
def pause_deck(effect: PauseDeck, emit: Emit, /) -> None:
    emit(DeckPaused(effect, 0, 0.0))


@runs(ResumeDeck, rail="sound")
def resume_deck(effect: ResumeDeck, emit: Emit, /) -> None:
    emit(DeckResumed(effect, 0, 0.0))


@runs(SeekDeck, rail="sound")
def seek_deck(effect: SeekDeck, emit: Emit, /) -> None:
    emit(DeckMoved(effect, 0, effect.seconds))


@runs(MarkDeck, rail="sound")
def mark_deck(effect: MarkDeck, emit: Emit, /) -> None:
    emit(DeckMarked(effect, 0))


@runs(ReadPosition, rail="sound")
def read_position(effect: ReadPosition, emit: Emit, /) -> None:
    emit(PositionRead(effect, 0.0))


@runs(SwapStream, rail="sound")
def swap_stream(_effect: SwapStream, _emit: Emit, /) -> None:
    pass


@runs(RepeatDeck, rail="sound")
def repeat_deck(effect: RepeatDeck, _emit: Emit, /) -> None:
    repeats.append(effect)


@runs(SendVoicePreset, rail="sound")
def send_voice_preset(effect: SendVoicePreset, emit: Emit, /) -> None:
    emit(VoicePresetTaken(effect, 0, "none"))


@runs(AwaitWaveform, rail="sound")
def await_waveform(_effect: AwaitWaveform, _emit: Emit, /) -> None:
    pass


@runs(DrawWaveform, rail="sound")
def draw_waveform(effect: DrawWaveform, emit: Emit, /) -> None:
    if effect.stream.endswith(":broken"):
        emit(WaveformFailed(effect, "mock stream broken"))
    else:
        emit(WaveformDrawn(effect, ""))


@runs(PlayQuickSound, rail="sound")
def play_quick_sound(effect: PlayQuickSound, emit: Emit, /) -> None:
    sent.append(effect)
    if effect.stream.endswith(":ends"):
        emit(QuickSoundEnded(effect))


@runs(SilenceQuickSounds, rail="sound")
def silence_quick_sounds(effect: SilenceQuickSounds, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(DuckMusic, rail="sound")
def duck_music(effect: DuckMusic, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(SendTestTone, rail="sound")
def send_test_tone(effect: SendTestTone, emit: Emit, /) -> None:
    emit(ToneSent(effect, 1))


@runs(SetMonitor, rail="sound")
def set_monitor(effect: SetMonitor, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(SetMonitorGain, rail="sound")
def set_monitor_gain(effect: SetMonitorGain, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(SetAutoLevel, rail="sound")
def set_auto_level(effect: SetAutoLevel, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(MuteVoice, rail="sound")
def mute_voice(effect: MuteVoice, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(ShareRawVoice, rail="sound")
def share_raw_voice(effect: ShareRawVoice, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(SetVoiceMonitor, rail="sound")
def set_voice_monitor(effect: SetVoiceMonitor, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(SetVoiceMonitorGain, rail="sound")
def set_voice_monitor_gain(effect: SetVoiceMonitorGain, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(PrepareTransition, rail="sound")
def prepare_transition(effect: PrepareTransition, emit: Emit, /) -> None:
    prepared.append(effect)
    if effect.load.stream.endswith(":broken"):
        emit(TransitionFailed(effect, "mock stream broken"))
    elif effect.load.stream.endswith(":beat"):
        emit(TransitionPlanned(effect, BEAT))
    elif effect.load.stream.endswith(":both"):
        emit(TransitionPlanned(effect, replace(BEAT, speed_out=0.98)))
    else:
        emit(TransitionPlanned(effect, FADE))


@runs(ArmTransition, rail="sound")
def arm_transition(effect: ArmTransition, emit: Emit, /) -> None:
    if prepared[-1].load.stream.endswith(":handover"):
        emit(DeckHandedOver(effect, 0, 0.0, 0.0))
        emit(TransitionEnded(effect, 0, 0.0, True))


@runs(DropTransition, rail="sound")
def drop_transition(effect: DropTransition, _emit: Emit, /) -> None:
    sent.append(effect)


@runs(AdoptDeck, rail="sound")
def adopt_deck(_effect: AdoptDeck, _emit: Emit, /) -> None:
    pass


def meter(frame: int, seconds: float) -> Meter:
    return Meter(
        frame=frame,
        seconds=seconds,
        aired=frame,
        out_seconds=0.0,
        track=0.0,
        mic=0.0,
        out=0.0,
        ring=True,
        readers=1,
        headroom_min_ms=None,
        dry_outs=0,
        lap_max_ms=0.0,
    )
