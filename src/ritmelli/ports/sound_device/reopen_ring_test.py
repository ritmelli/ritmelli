import threading
import time
from collections.abc import Callable, Iterable, Iterator
from itertools import groupby
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.audio import run as audio
from ritmelli.audio.effects import (
    FilterReaderBack,
    FilterReaderLost,
    MicRateChanged,
    MuteVoice,
    SendTestTone,
    SendVoicePreset,
    SetMonitor,
    SetMonitorGain,
    SetMusicGain,
    ToneSent,
)
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.messages import BLOCK, RATE, AudioEvent, ReadersChanged
from ritmelli.audio.run_deck_cases_test import A as SONG
from ritmelli.kernel import Event
from ritmelli.ports.shared_memory import filter_ring
from ritmelli.ports.sound_device import start
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesNotOpened,
    DevicesOpened,
    DevicesOpenedAtStart,
    MicChecked,
    OpenDevices,
)
from ritmelli.ports.sound_device.run import open_devices
from ritmelli.ports.sound_device.start_test import (
    FFMPEG,
    UMC,
    Mapping,
    Pc,
    until,
    voiced,
)
from ritmelli.ports.sound_device.start_test import layout as layout
from ritmelli.ports.sound_device.tuning import ANSWER_S
from ritmelli.ports.sound_device.wasapi import Opened

NOW = 1000
OLD = 123
NEW = 456
ASKED = OpenDevices("in 1", "out 2")
OPENED = DevicesOpened(ASKED, UMC, None)
REFUSED = OSError("Error opening OutputStream: Device unavailable")
AT_START = [DevicesOpenedAtStart(UMC, None), MicChecked(UMC, True)]
RATE_TOLD = MicRateChanged(RATE)
EFFECT = SendVoicePreset(b"effect", b"")

type Outcomes = Iterable[Opened | Exception]
type Started = Callable[[Outcomes, list[int]], list[Event]]


class Game:
    """A game that stays on the microphone OLD. At each block, its filter reads the
    target, the mute and the size of the voice effect, takes the music when OLD is the
    target, and answers the effect unless another filter has to. Silence in the ring is
    no music."""

    def __init__(self, mapping: Mapping) -> None:
        self.mapping = mapping
        self.reads = self.answers = True
        self.music = 0
        self.blocks: list[tuple[int, int, int]] = []
        self.left = threading.Event()

    def play(self) -> None:
        record = self.mapping.record
        slot = record["leitor"][0]
        slot["ep"][0], slot["batida"][0] = OLD, NOW
        while not self.left.wait(0.005):
            target, written = int(record["alvo"][0]), int(record["escrito"][0])
            slot["dono"][0] = here = self.reads and target == OLD
            new = range(int(slot["lido"][0]), written)
            heard = record["dados"][0].take(new, axis=0, mode="wrap").any(axis=1)
            self.music += here * int(heard.sum())
            slot["lido"][0] = written
            if self.answers:
                record["preset_feito"] = record["preset_seq"]
            mute, effect = int(record["sem_voz"][0]), int(record["preset_n"][0])
            self.blocks.append((target, mute, effect))

    def hears_music(self) -> bool:
        before = self.music
        return until(lambda: self.music > before + 5 * BLOCK)

    def gets_effect(self, posted: list[Event]) -> bool:
        seq = self.mapping.record["preset_seq"]
        ready = int(seq[0]) + 2
        audio.send_voice_preset(EFFECT, posted.append)
        return until(lambda: int(seq[0]) == ready)

    def targets(self) -> list[int]:
        return [each for each, _ in groupby(target for target, _, _ in self.blocks)]


@pytest.fixture
def game(layout: Path) -> Iterator[Game]:
    playing = Game(Mapping(layout, 0))
    thread = threading.Thread(target=playing.play, daemon=True)
    thread.start()
    yield playing
    playing.left.set()
    thread.join(5)


@pytest.fixture
def started(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    layout: Path,
    game: Game,
) -> Started:
    def begin(outcomes: Outcomes, targets: list[int]) -> list[Event]:
        pc = Pc(monkeypatch, game.mapping, voiced(lambda: None), 0)
        pc.open_devices.side_effect = outcomes
        pc.target_of_mic.side_effect = targets
        pc.decoder.return_value = opener(Tape(music(*[0.5] * 1000), None))
        monkeypatch.setattr(start, "voice_dll", lambda: None)
        monkeypatch.setattr(start, "rescan", mock.Mock())
        monkeypatch.setattr(start, "_sound", None)
        monkeypatch.setattr(filter_ring, "tick_ms", lambda: NOW)
        setup = start.SoundSetup("in 1", "out 1", FFMPEG, layout, None, None, None)
        posted = list[Event]()
        request.addfinalizer(start.start(posted.append, setup))
        return posted

    return begin


def beep(posted: list[Event]) -> bool:
    """The reply to a beep comes after every count of readers that was on its way."""
    before = len(posted)
    audio.send_test_tone(SendTestTone(), posted.append)
    return until(lambda: any(isinstance(each, ToneSent) for each in posted[before:]))


def readers() -> int | None:
    meter = audio.meter()
    return None if meter is None else meter.readers


def test_the_voice_stays_muted_and_the_music_goes_on_when_devices_fail_and_then_open(
    started: Started, game: Game
) -> None:
    """The voice effect goes on too. The filter of the game answers it while no device
    is open, so the rate is not told again."""
    game.mapping.record["voz_taxa"], game.answers = RATE, False
    heard, muted = list[bool](), (OLD, 1, len(EFFECT.data))

    def outcomes() -> Iterator[Opened | Exception]:
        yield voiced(lambda: None)
        heard.append(game.hears_music())
        yield REFUSED
        game.answers = True
        heard.append(game.hears_music())
        yield voiced(lambda: None)

    posted = started(outcomes(), [OLD, OLD])
    audio.set_music_gain(SetMusicGain(1.0), posted.append)
    audio.load_deck(SONG, posted.append)
    audio.mute_voice(MuteVoice(on=True), posted.append)
    assert game.gets_effect(posted) and until(lambda: RATE_TOLD in posted)
    assert until(lambda: game.blocks[-1:] == [muted])
    game.blocks.clear()
    open_devices(ASKED, posted.append)
    open_devices(ASKED, posted.append)
    heard.append(game.hears_music())
    assert (heard, {*game.blocks}) == ([True] * 3, {muted})
    assert posted.count(RATE_TOLD) == 1


def test_a_reader_that_comes_while_the_devices_are_closed_is_told_once_they_open(
    monkeypatch: pytest.MonkeyPatch, started: Started, game: Game
) -> None:
    """So is the rate, which sends the voice effect again, when the filter of Ritmelli
    closed before it answered the last one. An answer that comes late still counts."""
    game.mapping.record["voz_taxa"], game.answers = RATE, False
    came = list[bool]()

    def outcomes() -> Iterator[Opened | Exception]:
        yield voiced(lambda: None)
        game.reads = False
        came.append(until(lambda: readers() == 0))
        game.reads = True
        came.append(until(lambda: readers() == 1) and beep(posted))
        yield REFUSED
        yield from [voiced(lambda: None) for _ in range(3)]

    posted = started(outcomes(), [OLD] * 4)
    assert until(lambda: posted == [*AT_START, RATE_TOLD, FilterReaderBack()])
    assert game.gets_effect(posted)
    posted.clear()
    open_devices(ASKED, posted.append)
    closed = [FilterReaderLost(), ToneSent(SendTestTone(), 1)]
    assert came == [True, True]
    assert posted == [*closed, DevicesFailed(ASKED, str(REFUSED))]
    posted.clear()
    began = time.monotonic()
    open_devices(ASKED, posted.append)
    assert time.monotonic() - began < 1
    assert posted == [RATE_TOLD, FilterReaderBack(), OPENED, MicChecked(UMC, True)]
    waits = list[float]()

    def answered(seconds: float) -> None:
        waits.append(seconds)
        game.mapping.record["preset_feito"] = game.mapping.record["preset_seq"]

    monkeypatch.setattr(start, "time", mock.Mock(sleep=answered))
    posted.clear()
    open_devices(ASKED, posted.append)
    open_devices(ASKED, posted.append)
    assert (posted.count(OPENED), RATE_TOLD in posted, waits) == (2, False, [ANSWER_S])


@pytest.mark.parametrize("target", [NEW, 0])
def test_another_microphone_is_the_target_once_the_filter_of_the_old_one_let_go(
    monkeypatch: pytest.MonkeyPatch, started: Started, game: Game, target: int
) -> None:
    another, heard_at = voiced(lambda: None), list[int]()

    def headphones(_block: object) -> None:
        heard_at.append(int(game.mapping.record["alvo"][0]))

    monkeypatch.setattr(another.device, "headphones", headphones)

    def outcomes() -> Iterator[Opened]:
        yield voiced(lambda: None)
        game.blocks.clear()
        until(lambda: len(game.blocks) > 5)
        yield another

    game.mapping.record["voz_taxa"], game.answers = RATE, False
    posted = started(outcomes(), [OLD, target])
    assert until(lambda: posted == [*AT_START, RATE_TOLD, FilterReaderBack()])
    assert game.gets_effect(posted)
    audio.set_monitor(SetMonitor(on=True), posted.append)
    audio.set_monitor_gain(SetMonitorGain(1.0), posted.append)
    posted.clear()
    began = time.monotonic()
    open_devices(ASKED, posted.append)
    assert time.monotonic() - began < 1
    assert until(lambda: game.blocks[-1][0] == target) and beep(posted)
    told = [FilterReaderLost(), OPENED, MicChecked(UMC, target != 0)]
    but_the_rate = [each for each in posted if each != RATE_TOLD]
    assert but_the_rate == [*told, ToneSent(SendTestTone(), 0)]
    assert game.targets() == ([OLD, 0, NEW] if target else [OLD, 0])
    assert posted.count(RATE_TOLD) == len(game.targets()) - 1
    assert heard_at[0] == 0


def test_with_no_reader_each_microphone_is_the_target_as_soon_as_it_opens(
    started: Started, game: Game
) -> None:
    game.reads = False

    def outcomes() -> Iterator[Opened | Exception]:
        yield REFUSED
        game.blocks.clear()
        until(lambda: len(game.blocks) > 5)
        yield voiced(lambda: None)
        until(lambda: game.targets() == [0, NEW])
        yield voiced(lambda: None)

    posted = started(outcomes(), [NEW, OLD])
    open_devices(ASKED, posted.append)
    open_devices(ASKED, posted.append)
    assert until(lambda: game.targets() == [0, NEW, OLD])
    opened = [OPENED, MicChecked(UMC, True)]
    assert posted == [DevicesNotOpened(str(REFUSED)), *opened, *opened]


def test_a_count_of_readers_waits_for_the_one_being_told() -> None:
    told, waiting = list[AudioEvent](), list[threading.Thread]()
    lost, back, sound = ReadersChanged(0), ReadersChanged(1), mock.Mock()

    def tell(event: AudioEvent) -> None:
        if event == back:
            waiting.append(threading.Thread(target=meanwhile.pop()))
            waiting[-1].start()
            waiting[-1].join(0.1)
        told.append(event)

    in_use = start.FilterInUse(tell, lambda: True)
    meanwhile = [lambda: in_use.told(lost), lambda: in_use.close(sound)]
    in_use.told(back)
    waiting[0].join(5)
    in_use.open(sound, mock.Mock(), 0)
    waiting[1].join(5)
    assert told == [back, lost, back, lost]
