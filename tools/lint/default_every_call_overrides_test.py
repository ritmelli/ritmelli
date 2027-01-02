import ast
from pathlib import Path
from unittest import mock

import default_every_call_overrides as rule
import pytest

CASES = {
    "#2124": {
        "src/mic_check.py": "def after_restart(done: list[Report] | None = None): ...",
        "src/mic_setup.py": "import mic_check\nmic_check.after_restart(done)",
    },
    "#2731": {
        "src/disk.py": "def rewrite[T](path, made: Made[T], /, tries=TRIES) -> T: ...",
        "src/run.py": "from storage import disk\ndisk.rewrite(path, joined, tries=3)",
    },
    "a method": {
        "src/installation.py": "class Installation:\n  def draw(self, may=yes): ...",
        "src/sender.py": "self._installation.draw(lambda: not self._stopped)",
    },
    "#3121": {
        "src/standby.py": "def audio(ref, *, lane, unsaved=None): ...",
        "src/run.py": "import standby as of\nof.audio(ref, lane=lane, unsaved=first)",
        "src/sound.py": "heard = effect.audio, 'Á'",
    },
    "#3168": {
        "src/keep_trying.py": "def keep_trying(state, reason, /, down=False): ...",
        "src/failed.py": "from ops.keep_trying import keep_trying as f\nf(s, r, down)",
    },
}
GIVEN = {
    "#2124": ("src/mic_check.py:1", "done of after_restart"),
    "#2731": ("src/disk.py:1", "tries of rewrite"),
    "a method": ("src/installation.py:2", "may of draw"),
    "#3121": ("src/standby.py:1", "unsaved of audio"),
    "#3168": ("src/keep_trying.py:1", "down of keep_trying"),
}
CALLED = {
    "src/calls.py": "async def f(m, /, n=1): ...\ndef g(n=1): ...\nf(1, 2)",
    "src/calls_test.py": "import calls\ncalls.f(1)\ncalls.g(2)",
    "src/grid.py": "class Grid:\n  @classmethod\n  def of(cls, n=1): ...\nGrid.of(2)",
    "src/tape.py": "class Tape(Thread):\n  def join(self, n=1): ...\n''.join(names)",
}
MAY_OMIT = {
    "tools/call.py": "import calls\ncalls.f(1)",
    "src/value.py": "from calls import f\npartial(f, 1)",
    "src/target.py": "import calls\npartial(calls.f, 1)",
    "installer/star.py": "from calls import f\nf(1, *rest)",
    "src/package/__init__.py": "from calls import f as f",
    "src/package/calls.py": "def f(m): ...",
    "installer/e2e/build.ps1": "python -c 'import calls; calls.f(1)'",
    "tools/build.ps1": "python -c 'from calls import f; f(1)'",
}


def found(root: Path, files: dict[str, str]) -> list[str]:
    for where, text in files.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
    with mock.patch.object(rule, "FOUND", [*rule.index(root)]):
        hits = {w: rule.check(Path(w), ast.parse(""), "") for w in files}
    return [f"{where}:{line}: {said}" for where in files for line, said in hits[where]]


@pytest.mark.parametrize("pr", CASES)
def test_each_occurrence_fails_at_its_function(pr: str, tmp_path: Path) -> None:
    where, given = GIVEN[pr]
    said = f"{where}: every call outside the tests gives {given}."
    fix = " Drop its default, and fix any test."
    assert found(tmp_path, CASES[pr]) == [said + fix]


def test_one_use_that_may_omit_it_keeps_the_default(tmp_path: Path) -> None:
    of_f, of_grid = found(tmp_path / "alone", CALLED)
    assert of_f.startswith("src/calls.py:1: ")
    kept = {
        where: found(tmp_path / str(n), {**CALLED, where: text})
        for n, (where, text) in enumerate(MAY_OMIT.items())
    }
    assert kept == {where: [of_grid] for where in MAY_OMIT}
