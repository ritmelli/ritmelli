from pathlib import Path

import line_copied_between_scripts as rule
import pytest
from line_copied_between_scripts_test import plant

KERNEL = "src/ritmelli/kernel"
QUEUE = "src/ritmelli/features/queue"
REFUSE = [
    "def refuse(effect: Resolve, _emit: Emit, /) -> None:",
    "    raise RuntimeError(effect.ref)",
]
BOUND_REPLY = [
    "def test_an_executor_that_raises_ends_the_reply_bound_to_its_effect(",
    "    request: pytest.FixtureRequest,",
    ") -> None:",
    *(f"    {line}" for line in REFUSE),
]
FAILED = [
    "    track = cast(Track, state[PlaybackState].track)",
    '    refused = Rejected("queue.play_failed", title=track.title, reason=event.reason)',
    "    said = message(__name__, refused.key, **refused.params)",
    "    return Outcome(failed(state, said), rejected=refused)",
]
OCCURRENCES = {
    "#282": (
        {
            f"{KERNEL}/keeper_test.py": (57, REFUSE),
            f"{KERNEL}/reply_test.py": (104, BOUND_REPLY),
        },
        (f"{KERNEL}/keeper_test.py:57-58", f"{KERNEL}/reply_test.py:107-108"),
    ),
    "#284": (
        {
            f"{QUEUE}/on_deck_failed.py": (12, FAILED),
            f"{QUEUE}/on_resolve_failed.py": (12, FAILED),
        },
        (f"{QUEUE}/on_deck_failed.py:12-15", f"{QUEUE}/on_resolve_failed.py:12-15"),
    ),
}
IMPORTS = [
    "from ritmelli.features.playback.ops.started import NowPlaying",
    "from ritmelli.features.queue.ops.play_failed import play_failed",
    "from ritmelli.kernel import Outcome, State, on",
]
RESOLVE = [
    "from ritmelli.kernel import Emit, runs",
    "from ritmelli.sources.effects import (",
    "    Hit,",
    "    Resolve,",
    "    Resolved,",
    "    ResolveFailed,",
    "    SearchFailed,",
    "    SearchTracks,",
    "    TracksFound,",
    ")",
    "",
    "",
    '@runs(Resolve, rail="sources")',
    "def resolve(effect: Resolve, emit: Emit, /) -> None:",
]
FLAGS = [
    "        subprocess.DETACHED_PROCESS",
    "        | subprocess.CREATE_NEW_PROCESS_GROUP",
    "        | subprocess.CREATE_NO_WINDOW",
]
UNION = [
    "origin, args = get_origin(kind), get_args(kind)",
    "if origin in (Union, UnionType):",
]
FIELDS = [
    "    level: float | None = None",
    '    step: Literal["up", "down"] | None = None',
    "",
    "    def apply(self, state: State, /) -> Outcome[VolumeSet]:",
]
STATED = {
    f"{QUEUE}/on_deck_failed.py": (1, IMPORTS),
    f"{QUEUE}/on_resolve_failed.py": (1, IMPORTS),
    "src/ritmelli/sources/mock.py": (1, RESOLVE),
    "src/ritmelli/sources/run.py": (1, RESOLVE),
    "src/ritmelli/ports/process/run.py": (40, ["    flags = (", *FLAGS, "    )"]),
    "src/ritmelli/ports/process/run_test.py": (
        71,
        [
            "def test_spawn_detached_stays_in_a_job_that_refuses_breakaway() -> None:",
            "    detached = (",
            *FLAGS,
            "    )",
        ],
    ),
    f"{KERNEL}/codec.py": (53, UNION),
    f"{KERNEL}/contract.py": (14, UNION),
    "src/ritmelli/features/mix/volume.py": (40, FIELDS),
    "src/ritmelli/testing_test.py": (26, ['VOLUME = """', *FIELDS, '"""']),
}
STARTED = "    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()"
AUDIO = "src/ritmelli/audio"
ONNX = "src/ritmelli/ports/onnx"
PREPARE = [
    "def prepare(",
    "    self,",
    "    feed: Feed,",
    "    lufs: tuple[float | None, float | None],",
    "    done: Callable[[Planned | Plan], None],",
    "    before: float | None = None,",
    ") -> None:",
]
OPEN = [
    "def _open(",
    "    path: Path, chosen: onnxruntime.SessionOptions, providers: list[str]",
    ") -> onnxruntime.InferenceSession:",
]
OPENED = [
    "    onnxruntime.disable_telemetry_events()",
    "    return onnxruntime.InferenceSession(path, chosen, providers=providers)",
]
FAKES = {
    "#2270": {
        f"{AUDIO}/run_deck_cases_test.py": (74, [*PREPARE, "    done(PLANNED)"]),
        f"{AUDIO}/sound.py": (300, [*PREPARE, "    self._planning.notify()"]),
    },
    "#2794": {
        f"{ONNX}/session.py": (28, [*OPEN, *OPENED]),
        f"{ONNX}/session_test.py": (64, [*OPEN, "    return Opened(providers)"]),
    },
}


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_python_occurrence(pr: str, tmp_path: Path) -> None:
    files, places = OCCURRENCES[pr]
    assert plant(tmp_path, files) == [rule.MESSAGE.format(*places)]


def test_imports_decorators_an_idiom_and_what_a_test_states_pass(
    tmp_path: Path,
) -> None:
    assert plant(tmp_path, STATED) == []


def test_a_copy_of_80_characters_fails(tmp_path: Path) -> None:
    files = {
        "src/ritmelli/update/download.py": (54, [STARTED]),
        "src/ritmelli/update/run.py": (54, [STARTED]),
    }
    places = ("src/ritmelli/update/download.py:54", "src/ritmelli/update/run.py:54")
    assert plant(tmp_path, files) == [rule.MESSAGE.format(*places)]


def test_a_fake_repeats_a_signature_of_the_app_and_not_its_body(tmp_path: Path) -> None:
    for pr, files in FAKES.items():
        assert plant(tmp_path / pr, files) == []
    body = {f"{ONNX}/session_test.py": (64, [*OPEN, *OPENED])}
    places = (f"{ONNX}/session.py:31-32", f"{ONNX}/session_test.py:67-68")
    found = plant(tmp_path / "body", FAKES["#2794"] | body)
    assert found == [rule.MESSAGE.format(*places)]
    app = {f"{AUDIO}/{name}.py": (300, PREPARE) for name in ("run", "sound")}
    places = (f"{AUDIO}/run.py:303-305", f"{AUDIO}/sound.py:303-305")
    assert plant(tmp_path / "app", app) == [rule.MESSAGE.format(*places)]
