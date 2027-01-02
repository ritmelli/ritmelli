import threading
import weakref
from collections import OrderedDict
from concurrent.futures import Future
from pathlib import Path
from queue import SimpleQueue
from typing import Any

import pytest

import ritmelli.features
from ritmelli.audio import run
from ritmelli.audio.effects import DrawWaveform, WaveformDrawn
from ritmelli.audio.feeder import Decoder
from ritmelli.audio.feeder_test import Frozen, Tape, music, opener
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.run_waveform_test import attached
from ritmelli.audio.sound_test import drawer
from ritmelli.features.playback.waveform import Waveform
from ritmelli.kernel import Emit, Event, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.storage.effects import FindAudio
from ritmelli.storage.mock import find_audio

type Search = tuple[FindAudio, Emit]

WAIT = float(Waveform.TIMEOUT)
NO_WAVEFORM = "playback.no_waveform"


class App:
    def __init__(
        self, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.now, self.first, self.opened = 0.0, Frozen(), list[str]()
        self.searches, self._begun = list[Search](), SimpleQueue[Search]()
        self._queued = SimpleQueue[str]()
        monkeypatch.setattr("ritmelli.audio.sound.time.monotonic", lambda: self.now)
        found = executors("mock", EFFECT_PACKAGES)
        found |= executors("run", ("ritmelli.audio",))
        found[DrawWaveform] = found[DrawWaveform]._replace(run=self._draw)
        found[FindAudio] = found[FindAudio]._replace(run=self._find)
        self._keeper = Keeper(discover(ritmelli.features), found, State())
        sound = attached(request, opener(), self._open, self._keeper.post)
        sound.start()
        self._keeper.start()
        request.addfinalizer(self._keeper.stop)

    def ask(self, record: str, at: float) -> Future[Reply]:
        self.now = at
        args = {"ref": f"shelf:{record}"}
        reply = self._keeper.submit("waveform", args, Role.PC, "")
        self.searches.append(self._begun.get(timeout=1))
        return reply

    def find(self, at: float) -> None:
        self.now = at
        find_audio(*self.searches.pop(0))
        self._queued.get(timeout=1)

    def _find(self, effect: FindAudio, emit: Emit) -> None:
        self._begun.put((effect, emit))

    def _draw(self, effect: DrawWaveform, emit: Emit) -> None:
        run.draw_waveform(effect, emit)
        self._queued.put(effect.stream)

    def _open(self, stream: str) -> Decoder:
        self.opened.append(stream.removeprefix("memory:shelf:"))
        return self.first if len(self.opened) == 1 else Tape(music(0.5), None)


def refusal(reply: Future[Reply]) -> str | None:
    error = reply.result(1).error
    return error and error.key


@pytest.fixture
def app(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> App:
    return App(request, monkeypatch)


@pytest.mark.parametrize(("second", "answer"), [("other", NO_WAVEFORM), ("mix", None)])
def test_an_ask_past_its_wait_opens_no_file_when_its_search_ended_late(
    app: App, second: str, answer: str | None
) -> None:
    app.ask("mix", 0.0)
    app.find(0.0)
    assert app.first.reading.wait(1)
    late = app.ask(second, WAIT)
    app.find(WAIT + 0.75)
    song = app.ask("song", 2 * WAIT)
    app.find(2 * WAIT)
    app.now = 2 * WAIT + 0.4
    app.first.close()
    assert (song.result(1).error, app.opened) == (None, ["mix", "song"])
    assert refusal(late) == answer


def test_a_file_is_drawn_for_all_while_one_of_its_callers_still_waits(app: App) -> None:
    app.ask("mix", 0.0)
    app.find(0.0)
    assert app.first.reading.wait(1)
    pages = [app.ask("other", WAIT), app.ask("other", WAIT + 0.5)]
    for _ in pages:
        app.find(WAIT + 0.75)
    app.now = 2 * WAIT + 0.4
    app.first.close()
    assert [page.result(1).error for page in pages] == [None, None]
    assert app.opened == ["mix", "other"]


def test_an_ask_after_the_first_gave_up_shares_its_drawing_also_as_that_ends(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending, at_the_lock = threading.Event(), threading.Event()

    class Watched(threading.Condition):
        def __enter__(self) -> bool:
            if ending.is_set():
                at_the_lock.set()
            return super().__enter__()

    class Asked(OrderedDict[Any, Any]):
        def setdefault(self, key: Any, default: Any = None) -> Any:
            if key in self:
                ending.set()
                rig.first.close()
                assert at_the_lock.wait(1)
            return super().setdefault(key, default)

    monkeypatch.setattr("ritmelli.audio.sound.Condition", Watched)
    monkeypatch.setattr("ritmelli.audio.sound.OrderedDict", Asked)
    rig = App(request, monkeypatch)
    pages = list[Future[Reply]]()
    for at in (0.0, WAIT):
        pages.append(rig.ask("mix", at))
        rig.find(at)
        assert rig.first.reading.wait(1)
    assert [page.result(1).error for page in pages] == [None, None]
    assert rig.opened == ["mix"]


def test_an_ask_that_comes_as_the_drawing_of_its_file_ends_opens_it_no_second_time(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first, answers, events = Frozen(), list[Event](), SimpleQueue[Event]()

    class Ending(threading.Condition):
        def __enter__(self) -> bool:
            ours = threading.current_thread() is threading.main_thread()
            if ours and first.reading.is_set() and not first.closed.is_set():
                first.close()
                answers.append(events.get(timeout=1))
            return super().__enter__()

    monkeypatch.setattr("ritmelli.audio.sound.Condition", Ending)
    ask = DrawWaveform(str(tmp_path / "mix.webm"))
    Path(ask.stream).touch()
    attached(request, opener(), drawer(first), list[Event]().append).start()
    run.draw_waveform(ask, events.put)
    assert first.reading.wait(1)
    run.draw_waveform(ask, events.put)
    answers.append(events.get(timeout=1))
    assert answers == [WaveformDrawn(ask, "")] * 2


def test_a_wait_is_forgotten_once_it_ends_and_not_before(app: App) -> None:
    missing = app.ask("mock:missing", 0.0)
    left = weakref.ref(app.searches[0][0])
    find_audio(*app.searches.pop())
    assert refusal(missing) == "playback.no_audio_file"
    times = {"late": 0.0, "song": WAIT / 2, "other": WAIT}
    late, *others = [app.ask(record, at) for record, at in times.items()]
    assert left() is None
    for _ in times:
        app.find(WAIT)
    app.first.close()
    assert [page.result(1).error for page in others] == [None, None]
    assert (refusal(late), app.opened) == (NO_WAVEFORM, ["song", "other"])
