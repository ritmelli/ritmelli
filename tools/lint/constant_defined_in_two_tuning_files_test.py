import ast
from pathlib import Path

import constant_defined_in_two_tuning_files as rule
import pytest

ROOT = Path(__file__).parents[2]
IMPORT = "from ritmelli.kernel import Constant\n"
AUDIO = "src/ritmelli/audio/tuning.py"
CHILD = "src/ritmelli/ports/voice_changer/tuning.py"
PITCH = "src/ritmelli/audio/voice_changer/tuning.py"
LIBRARY = "src/ritmelli/features/library/tuning.py"
AUTOPLAY = "src/ritmelli/features/autoplay/tuning.py"
RING_OF_THE_APP = """\
RING_RETRY_S = Constant(
    1.0, "s", why="The ring exists only while a microphone with the filter is in use."
)
"""
RING_OF_THE_CHILD = """\
RING_RETRY_S = Constant(
    0.25, "s", why="A try is one call to Windows, so the child tries often."
)
"""
FAILED_RECORD = """\
FAILED_AGAIN_AFTER = Constant(
    600.0,
    "s",
    why="A record whose analysis failed waits this long before it can be asked again,"
    " as v0.7.0 did. Sooner, a file that fails each time takes the one analysis child"
    " of the app again and again.",
)
"""
FAILED_MEASURE = """\
FAILED_AGAIN_AFTER = Constant(
    600.0,
    "s",
    why="A measure that failed, on a stream that was down or a network that dropped,"
    " is asked again after this, as v0.7.0 did. Sooner, a stream that stays down"
    " takes the one analysis child of the app again and again.",
)
"""
OCCURRENCES = {
    "#1085": (
        "RING_RETRY_S",
        {AUDIO: (6, RING_OF_THE_APP), CHILD: (12, RING_OF_THE_CHILD)},
    ),
    "#1224": (
        "FAILED_AGAIN_AFTER",
        {LIBRARY: (16, FAILED_RECORD), AUTOPLAY: (37, FAILED_MEASURE)},
    ),
}
NOT_A_CONSTANT = """\
PLAIN = 1.0
SCALE = math.log2(2)
WHY: str = "the same"
"""
SHARED = """\
RETRY = Constant(1.0, "s", why="")
FAILED_AGAIN_AFTER = Constant(600.0, "s", why="")
"""
HEAD = {
    "src/ritmelli/features/library/ops/tuning.py": (3, SHARED),
    LIBRARY: (3, f'COVER_RETRY = Constant(60.0, "s", why="")\n{NOT_A_CONSTANT}'),
    AUTOPLAY: (3, f'SAME_ARTIST = Constant(10.0, "cost", why="")\n{NOT_A_CONSTANT}'),
    AUDIO: (6, RING_OF_THE_APP),
    CHILD: (12, 'RING_WAIT_STEP_S = Constant(0.25, "s", why="")\n'),
    "src/ritmelli/features/library/ops/played.py": (3, 'RETRY = Constant(1.0, "s")\n'),
    "tools/planted/tuning.py": (3, 'UNSEEN = Constant(1.0, "s", why="")\n'),
}


def planted(root: Path, files: dict[str, tuple[int, str]]) -> dict[str, str]:
    sources = {
        where: IMPORT + "\n" * (at - 2) + text for where, (at, text) in files.items()
    }
    for where, source in sources.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(source, "utf-8")
    return sources


def flagged(
    root: Path, files: dict[str, tuple[int, str]], monkeypatch: pytest.MonkeyPatch
) -> dict[str, list[tuple[int, str]]]:
    sources = planted(root, files)
    monkeypatch.setattr(rule, "DEFINED", rule.defined(root))
    return {
        where: rule.check(Path(where), ast.parse(source), source)
        for where, source in sources.items()
    }


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(
    pr: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, files = OCCURRENCES[pr]
    first, second = files
    assert flagged(tmp_path, files, monkeypatch) == {
        first: [(files[first][0], rule.MESSAGE.format(name, second))],
        second: [(files[second][0], rule.MESSAGE.format(name, first))],
    }


def test_one_tuning_file_for_each_name_and_what_is_not_a_constant_there_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = flagged(tmp_path, HEAD, monkeypatch)
    assert found == {where: [] for where in HEAD}


def test_an_annotated_constant_and_a_name_in_three_files_are_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        AUDIO: (6, 'RING_RETRY_S: Constant = Constant(1.0, "s", why="")\n'),
        CHILD: (12, 'RING_RETRY_S = Constant(0.25, "s", why="")\n'),
        PITCH: (3, 'RING_RETRY_S = Constant(0.5, "s", why="")\n'),
    }
    found = flagged(tmp_path, files, monkeypatch)
    for where, (line, _) in files.items():
        [(at, message)] = found[where]
        others = [other for other in files if other != where]
        assert (at, [other in message for other in others]) == (line, [True, True])


def test_the_index_holds_each_tuning_file_of_this_repo() -> None:
    held = {where for paths in rule.DEFINED.values() for where in paths}
    files = {p.relative_to(ROOT).as_posix() for p in ROOT.glob("src/**/tuning.py")}
    assert held == files
