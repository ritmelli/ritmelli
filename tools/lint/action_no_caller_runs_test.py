import ast
from pathlib import Path
from unittest import mock

import action_no_caller_runs as rule
import pytest

VOLUME = """\
def volume(name: str) -> float | None:
    enter_com()
    found = _endpoint(_enumerator(), name)
    return None if found is None else found.GetMasterVolumeLevelScalar()


def set_volume(name: str, level: float) -> None:
    enter_com()
    found = _endpoint(_enumerator(), name)
    if found is not None:
        found.SetMasterVolumeLevelScalar(level, None)


def start_volume(active_mic: Callable[[], str | None], post: Emit) -> Stop:
    return Thread(target=keep, daemon=True).start
"""
ADD_SIMILAR = """\
from dataclasses import replace

from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Similar


def add_similar(state: State, tracks: tuple[Similar, ...], /) -> State:
    for each in tracks:
        state, entry = numbered(state, Entry("", each.hit.ref, each.hit.title))
    return state
"""
OCCURRENCES = {
    "#830": {
        "src/ritmelli/ports/win_volume/run.py": "\n" * 165 + VOLUME,
        "src/ritmelli/ports/win_volume/run_test.py": (
            "def fake_device(audio: SimpleNamespace) -> type[Any]:\n    return audio\n"
        ),
        "src/ritmelli/ports/win_volume/volume_test.py": (
            "from ritmelli.ports.win_volume import com, run\n"
            "from ritmelli.ports.win_volume.run_test import fake_device\n"
            "assert (run.volume(SECOND), run.volume(NOWHERE)) == (0.75, None)\n"
            "run.set_volume(SECOND, 0.25)\n"
            "run.start_volume(lambda: FIRST, posted.append)()\n"
        ),
        "src/ritmelli/ports/sound_device/start.py": (
            "from ritmelli.ports.win_volume.run import devices, start_volume\n"
        ),
    },
    "#1235": {
        "src/ritmelli/features/queue/ops/add_similar.py": ADD_SIMILAR,
        "src/ritmelli/features/queue/ops/add_similar_test.py": (
            "from ritmelli.features.queue.ops.add_similar import add_similar\n"
        ),
        "src/ritmelli/features/library/delete_order_test.py": (
            "from ritmelli.features.queue.ops.add_similar import add_similar\n"
        ),
        "src/ritmelli/features/queue/ops/numbered.py": (
            "def numbered(state: State, entry: Entry, /) -> tuple[State, Entry]:\n"
            "    return state, entry\n"
        ),
        "src/ritmelli/features/queue/ops/numbered_test.py": (
            "from ritmelli.features.queue.ops.numbered import numbered\n"
        ),
        "src/ritmelli/features/queue/enqueue.py": (
            "from ritmelli.features.queue.ops.numbered import numbered\n"
        ),
    },
}
FLAGGED = {
    "#830": [
        ("src/ritmelli/ports/win_volume/run.py", 166, "volume"),
        ("src/ritmelli/ports/win_volume/run.py", 172, "set_volume"),
    ],
    "#1235": [("src/ritmelli/features/queue/ops/add_similar.py", 9, "add_similar")],
}
READ_WHERE_TESTS_CANNOT_SEE = {
    "src/ritmelli/storage/__init__.py": "def folder() -> Path:\n    return Path()\n",
    "src/ritmelli/storage/folder_test.py": "from ritmelli import storage\nstorage.folder()\n",
    "src/ritmelli/app.py": (
        "import sys\n"
        "import ritmelli.transports.run\n"
        "from ritmelli import storage\n\n"
        'MODES = {"--run": ritmelli.transports.run.main}\n'
        "keeper.start(storage)\n"
    ),
    "src/ritmelli/transports/run.py": "def main(args: Sequence[str]) -> int:\n    return 0\n",
    "src/ritmelli/transports/run_test.py": "from ritmelli.transports.run import main\n",
    "src/ritmelli/sources/child.py": (
        "def main(args: Sequence[str]) -> int:\n"
        '    source = importlib.import_module(f"ritmelli.sources.{args[0]}.source")\n'
        "    serve(source.ANSWERS, source.said, lines, out)\n"
    ),
    "src/ritmelli/sources/youtube/source.py": (
        "def said(error: Exception) -> tuple[str, bool]:\n    return str(error), False\n"
    ),
    "src/ritmelli/sources/youtube/source_test.py": (
        "from ritmelli.sources.youtube import source\nsource.said(ValueError())\n"
    ),
    "tools/ui.py": (
        "from ritmelli.transports import contract\n"
        'if contract.main(["--types", str(ui / "src" / "contract.d.ts")]):\n'
        "    sys.exit(1)\n"
    ),
    "src/ritmelli/transports/contract.py": "def main(args: Sequence[str]) -> int:\n    return 0\n",
    "src/ritmelli/transports/contract_test.py": (
        "from ritmelli.transports import contract\ncontract.main([])\n"
    ),
}
LEFT_TO_OTHERS = {
    "src/ritmelli/ports/win_volume/run.py": (
        '@runs(SetMicVolume, rail="devices")\n'
        "def set_mic_volume(effect: SetMicVolume, _emit: Emit, /) -> None:\n"
        "    _asked.append(effect.level)\n\n\n"
        "@cache\ndef core_audio() -> SimpleNamespace:\n    return SimpleNamespace()\n\n\n"
        "def _enumerator() -> Any:\n    return core_audio().IMMDeviceEnumerator\n"
    ),
    "src/ritmelli/ports/win_volume/volume_test.py": (
        "from ritmelli.ports.win_volume import run\n"
        "run.set_mic_volume(SetMicVolume(level), print)\naudio = run.core_audio()\n"
    ),
    "src/ritmelli/testing.py": "def sent[C: Command](kind: type[C], /) -> C:\n    return kind\n",
    "src/ritmelli/features/mix/volume_test.py": "from ritmelli.testing import run, sent\n",
    "src/ritmelli/audio/transition/planner.py": (
        "def volume(level: float) -> float:\n    return level\n"
    ),
    "src/ritmelli/kernel/keeper_test.py": (
        "from ritmelli.testing_test import NEEDS, VOLUME, volume\n"
    ),
    "tools/shot.py": "def isolated(tab: Tab) -> Tab:\n    return tab\n",
    "tools/shot_browser_test.py": "from shot import isolated\n",
}
READ_BY_TEST_SIDE_ONLY = {
    "src/ritmelli/machine/mic_check.py": "def device_of(name: str) -> str:\n    return name\n",
    "conftest.py": (
        "from ritmelli.machine import mic_check as check\ncheck.device_of(name)\n"
    ),
    "tools/lint/ruff/I001/pr68.py": "from ritmelli.machine.mic_check import device_of\n",
    "src/ritmelli/kernel/codec.py": (
        "def encode(value: object) -> str:\n    return ''\n\n\n"
        "def _decode(kind: Any, given: Json, name: str) -> object:\n"
        "    return tuple(_decode(kind, each, name) for each in given)\n\n\n"
        "def _fits(kind: Any, given: Json) -> bool:\n    return True\n\n\n"
        "def _known(pairs: list[tuple[Any, bool]]) -> list[Any]:\n"
        "    return [kind for kind, _fits in pairs]\n"
    ),
    "src/ritmelli/testing.py": "from ritmelli.kernel.codec import decode, encode\n",
    "src/ritmelli/kernel/codec_test.py": "from ritmelli.kernel.codec import _decode, _fits\n",
    "src/ritmelli/machine/__init__.py": "def describe() -> str:\n    return ''\n",
    "src/ritmelli/machine/describe_test.py": "from ritmelli.machine import describe\n",
    "installer/voices.py": "def shipped(root: Path) -> list[str]:\n    return []\n",
    "installer/voices_test.py": "from voices import shipped\n",
    "src/ritmelli/transports/run.py": (
        "async def home_site(runner: AppRunner, address: str, port: int, /) -> Home:\n"
        "    return Home(address)\n"
    ),
    "src/ritmelli/transports/run_home_test.py": (
        'from ritmelli.transports import run\nrun.home_site(runner, "127.0.0.1", 0)\n'
    ),
}


def flagged(root: Path, files: dict[str, str]) -> list[str]:
    for where, text in files.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
    with mock.patch.object(rule, "READ", rule.index(root)):
        return [
            f"{where}:{line}: {message}"
            for where, text in files.items()
            for line, message in rule.check(Path(where), ast.parse(text), text)
        ]


def said(where: str, line: int, name: str) -> str:
    return f"{where}:{line}: {rule.MESSAGE.format(name)}"


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence_and_not_the_neighbour_the_code_calls(
    pr: str, tmp_path: Path
) -> None:
    assert flagged(tmp_path, OCCURRENCES[pr]) == [said(*hit) for hit in FLAGGED[pr]]


def test_a_read_through_a_passed_module_its_stem_a_dotted_import_or_tools_passes(
    tmp_path: Path,
) -> None:
    assert flagged(tmp_path, READ_WHERE_TESTS_CANNOT_SEE) == []


def test_a_registered_function_one_its_file_reads_one_no_file_reads_and_tools_pass(
    tmp_path: Path,
) -> None:
    assert flagged(tmp_path, LEFT_TO_OTHERS) == []


def test_a_def_only_the_test_side_reads_is_flagged_also_async_self_calling_or_stored(
    tmp_path: Path,
) -> None:
    assert flagged(tmp_path, READ_BY_TEST_SIDE_ONLY) == [
        said("src/ritmelli/machine/mic_check.py", 1, "device_of"),
        said("src/ritmelli/kernel/codec.py", 1, "encode"),
        said("src/ritmelli/kernel/codec.py", 5, "_decode"),
        said("src/ritmelli/kernel/codec.py", 9, "_fits"),
        said("src/ritmelli/machine/__init__.py", 1, "describe"),
        said("installer/voices.py", 1, "shipped"),
        said("src/ritmelli/transports/run.py", 1, "home_site"),
    ]
