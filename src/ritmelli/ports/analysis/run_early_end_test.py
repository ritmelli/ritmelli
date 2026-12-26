import threading
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.analysis import run
from ritmelli.ports.analysis.effects import AnalysisFailed, AnalyzeTrack


class Ended:
    def send(self, _line: str) -> None:
        raise BrokenPipeError


def test_a_child_that_ends_as_it_opens_still_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readers: list[threading.Thread] = []

    def open_ended(
        _argv: Sequence[str],
        heard: Callable[[str | None], None],
        _said: Callable[[str], None],
        _timeout: float | None,
    ) -> Ended:
        reader = threading.Thread(target=heard, args=(None,), daemon=True)
        reader.start()
        reader.join(0.1)
        readers.append(reader)
        return Ended()

    class LateStore(dict[object, object]):
        def __setitem__(self, child: object, effect: object) -> None:
            readers[0].join(0.1)
            super().__setitem__(child, effect)

    monkeypatch.setattr(run, "open_below_normal", open_ended)
    monkeypatch.setattr(run, "_paths", {"ffmpeg": Path("ffmpeg.exe")})
    monkeypatch.setattr(run, "_running", LateStore())
    asked = AnalyzeTrack("r1", "one.flac")
    events: list[Event] = []
    with pytest.raises(BrokenPipeError):
        run.analyze_track(asked, events.append)
    for reader in readers:
        reader.join()
    assert events == [AnalysisFailed(asked, "the analysis ended with no answer")]
