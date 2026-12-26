import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.voice_changer import effects, run

LAYOUT = Path("ring.layout.json")
OFF = ("voice_track_off", LAYOUT)
STOPPED = [("send", "stop"), ("close",), ("wait", 5.0)]
KILLED = [("kill", "app"), ("wait", 5.0)]
Heard = Callable[[str | None], None]
Journal = list[tuple[object, ...]]


def prepare_two_voices(
    monkeypatch: pytest.MonkeyPatch,
    opener: object,
    voice_track_off: Callable[[Path], None],
) -> None:
    monkeypatch.setattr(run, "open_child", opener)
    monkeypatch.setattr(run, "voice_track_off", voice_track_off)
    monkeypatch.setattr(run, "configs", {})
    monkeypatch.setattr(run, "voice_changers", [])
    voices = {"deep": Path("deep"), "high": Path("high")}
    run.prepare(Path("engine"), voices, LAYOUT)


class Child:
    def __init__(self, argv: list[str], heard: Heard, journal: Journal) -> None:
        self.argv = argv
        self.heard = heard
        self.journal = journal

    def __getattr__(self, name: str) -> Callable[..., int]:
        def exits_at_once(*args: object) -> int:
            self.journal.append((name, *args))
            return 0

        return exits_at_once


class Opened(list[Child]):
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.events: list[Event] = []
        self.journal: Journal = []
        prepare_two_voices(monkeypatch, self.open, self.voice_track_off)

    def open(
        self, argv: list[str], heard: Heard, said: Callable[[str], None], timeout: None
    ) -> Child:
        said("opened")
        self.journal.append(("open", json.loads(argv[-1])["voice"]))
        self.append(Child(argv, heard, self.journal))
        return self[-1]

    def voice_track_off(self, layout: Path) -> None:
        self.journal.append(("voice_track_off", layout))

    def start(self, effect: effects.StartVoiceChanger) -> None:
        run.start_voice_changer(effect, self.events.append)

    def stop(self) -> None:
        run.stop_voice_changer(effects.StopVoiceChanger(), self.events.append)


def test_the_child_gets_the_folders_of_its_voice_and_a_voice_not_prepared_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    unknown = effects.StartVoiceChanger("other", None)
    opened.start(effects.StartVoiceChanger("high", 110.0))
    opened.start(unknown)
    [[*program, config]] = [child.argv for child in opened]
    assert program == [sys.executable, "-m", "ritmelli.app", "--voice-changer"]
    folders = {"voice_engine": "engine", "voice": "high", "layout": "ring.layout.json"}
    assert json.loads(config) == {**folders, "speaker_hz": 110.0}
    assert opened.events == [effects.VoiceChangerFailed(unknown, "voice")]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert run.argv("{}") == [sys.executable, "--voice-changer", "{}"]


def test_each_line_of_the_child_gives_its_event_and_the_rest_goes_to_the_log(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened = Opened(monkeypatch)
    asked = effects.StartVoiceChanger("deep", None)
    opened.start(asked)
    reasons = ("filter", "voice", "engine", "card", "convert", "unknown")
    for line in ("ready", "listening 0.500", "measured 150.0 2.00", "loading"):
        opened[0].heard(line)
    for reason in reasons:
        opened[0].heard(f"error {reason} at the start")
    assert opened.events == [
        effects.VoiceChangerListening(asked, 0.5),
        effects.VoiceChangerMeasured(asked, 150.0),
        *(effects.VoiceChangerFailed(asked, reason) for reason in reasons[:5]),
        effects.VoiceChangerFailed(asked, "ended"),
    ]
    assert capsys.readouterr().err == (
        "voice changer: opened\nvoice changer: ready\nvoice changer: loading\n"
    )


def test_the_end_gives_ended_unless_an_error_or_a_stop_came_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    alone = effects.StartVoiceChanger("deep", None)
    failed = effects.StartVoiceChanger("high", None)
    stopped = effects.StartVoiceChanger("deep", 110.0)
    opened.start(alone)
    opened[0].heard(None)
    opened.start(failed)
    opened[1].heard("error card no DirectML device")
    opened[1].heard(None)
    opened.start(stopped)
    opened[2].heard("ready")
    opened.start(stopped)
    opened[2].heard(None)
    opened.stop()
    opened[3].heard(None)
    assert opened.events == [
        effects.VoiceChangerFailed(alone, "ended"),
        effects.VoiceChangerFailed(failed, "card"),
    ]


def test_a_start_stops_the_live_child_and_opens_the_next_after_its_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    opened.start(effects.StartVoiceChanger("deep", None))
    opened[0].heard("ready")
    opened.start(effects.StartVoiceChanger("high", None))
    assert opened.journal == [OFF, ("open", "deep"), *STOPPED, OFF, ("open", "high")]


def test_a_start_turns_the_voice_track_off_before_its_child_and_a_kill_after_the_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = Opened(monkeypatch)
    opened.start(effects.StartVoiceChanger("deep", None))
    opened.stop()
    assert opened.journal == [OFF, ("open", "deep"), *KILLED, OFF]
