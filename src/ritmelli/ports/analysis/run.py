import json
import threading
import time
from pathlib import Path

from ritmelli.kernel import Emit, runs
from ritmelli.ports.analysis.effects import (
    AnalysisFailed,
    AnalyzeTrack,
    StopAnalysis,
    TrackAnalyzed,
)
from ritmelli.ports.analysis.tuning import ANALYZE_S
from ritmelli.ports.process.child import Child, app_argv, open_below_normal

_paths: dict[str, Path | None] = {}
_running: dict[Child, AnalyzeTrack] = {}


def use(ffmpeg: Path, downbeat: Path | None) -> None:
    _paths.update(ffmpeg=ffmpeg, downbeat=downbeat)


def _stop() -> AnalyzeTrack | None:
    try:
        child, effect = _running.popitem()
    except KeyError:
        return None
    child.kill()
    return effect


def close() -> None:
    _stop()


def _answer(
    effect: AnalyzeTrack, line: str | None, began: float
) -> AnalysisFailed | TrackAnalyzed:
    if line is None:
        if time.perf_counter() - began >= ANALYZE_S:
            return AnalysisFailed(effect, f"the analysis passed {ANALYZE_S:g} s")
        return AnalysisFailed(effect, "the analysis ended with no answer")
    answer = json.loads(line)
    if "error" in answer:
        return AnalysisFailed(effect, answer["error"])
    return TrackAnalyzed(effect, answer["lufs"], answer["start"], answer["end"])


@runs(AnalyzeTrack, rail="general")
def analyze_track(effect: AnalyzeTrack, emit: Emit, /) -> None:
    if not _paths:
        emit(AnalysisFailed(effect, "the analysis is not set up"))
        return
    _stop()
    known = threading.Event()

    def heard(line: str | None) -> None:
        known.wait()
        if _running.pop(child, None) is not None:
            emit(_answer(effect, line, began))

    began = time.perf_counter()
    child = open_below_normal(app_argv("--analyze"), heard, lambda _: None, ANALYZE_S)
    _running[child] = effect
    known.set()
    request = {"stream": effect.stream, "duration": effect.duration, **_paths}
    child.send(json.dumps(request, default=str))
    child.close()


@runs(StopAnalysis, rail="general")
def stop_analysis(_effect: StopAnalysis, emit: Emit, /) -> None:
    stopped = _stop()
    if stopped is not None:
        emit(AnalysisFailed(stopped, "stopped"))
