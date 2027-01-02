import ast
from pathlib import Path

import installed_name_as_bare_literal as rule
import pytest

UPDATE = '''def update(args: Sequence[str]) -> int:
    """Alone, the round of the update task. The setup runs tarefa, which creates the
    task, and the uninstaller runs remove, which ends and deletes it."""
    action = args[0] if args else None
    if action == "remove":
        tasks.delete(UPDATE_TASK, end=True)
        return 0
    if action not in (None, "tarefa"):
        print(f"unknown mode: {action}")
        return UNKNOWN
'''
SAVE = """def _save(fx: winreg.HKEYType, saved: winreg.HKEYType, off: int) -> None:
    for name in SAVED_SLOTS:
        if (value := _read(fx, name)) is None:
            with contextlib.suppress(OSError):
                winreg.DeleteValue(saved, name)
        else:
            winreg.SetValueEx(saved, name, 0, value[1], value[0])
    winreg.SetValueEx(saved, "_sem_melhorias", 0, winreg.REG_DWORD, 1 if off else 0)
    missing = [name for name in CREATED_SLOTS if _read(fx, name) is None]
    winreg.SetValueEx(saved, "_ausentes", 0, winreg.REG_MULTI_SZ, missing)
"""
OPENED = 'here = folder / "library"\n'
READ_OLD = 'f"library/{path.name} does not open ({why}): none of its {what}"\n'
CASES = {
    "#26": (
        "src/ritmelli/app.py",
        UPDATE,
        {
            '"remove"': "UPDATE_ACTIONS[1] or MIC_ACTIONS[1]",
            '"tarefa"': "UPDATE_ACTIONS[0]",
        },
    ),
    "#54": (
        "src/ritmelli/machine/mic_slots.py",
        SAVE,
        {'"_sem_melhorias"': "ENHANCEMENTS_OFF", '"_ausentes"': "MISSING"},
    ),
    "#579": ("src/ritmelli/storage/shelf/run.py", OPENED, {'"library"': "LIBRARY"}),
    "#1217": (
        "src/ritmelli/storage/album_tracks/run.py",
        READ_OLD,
        {"library": "LIBRARY"},
    ),
}
each = pytest.mark.parametrize(("path", "source", "names"), CASES.values(), ids=CASES)


def hits(path: str, source: str) -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(source), source)


@each
def test_it_flags_each_occurrence(
    path: str, source: str, names: dict[str, str]
) -> None:
    found, lines = dict(hits(path, source)), source.splitlines()
    for literal, name in names.items():
        line = next(n for n, text in enumerate(lines, 1) if literal in text)
        assert name in found.pop(line)
    assert found == {}


def test_a_test_a_feature_a_source_and_a_word_out_of_a_path_pass() -> None:
    assert hits("src/ritmelli/machine/mic_slots_test.py", SAVE) == []
    assert hits("src/ritmelli/machine/installed.py", SAVE) == []
    assert hits("src/ritmelli/features/library/ops/read_only.py", READ_OLD) == []
    planted = (
        'X = "_ausentes"\n'
        'MODES = ("--atualizador", "--microfone", "instala-todos")\n'
        'show(page, "Ritmelli", folder + "library")\n'
        'old = base() / "Vitrola"\n'
    )
    found = hits("src/ritmelli/update/planted_word.py", planted)
    assert sorted(n for n, _ in found) == [1, 2, 2, 2, 4]
    said = dict(found)
    assert said[1] == "the text of MISSING in ritmelli.machine.installed. Use the name."
    assert said[4] == "the text of OLD in ritmelli.storage.legacy.folder. Use the name."
    old = 'base() / "Vitrola"\nOLD = "Vitrola"\n'
    in_machine = hits("src/ritmelli/machine/planted_old.py", old)
    assert in_machine == [(1, said[4]), (2, said[4])]
    wrapped = 'here = (\n    base()\n    / "Vitrola"\n)\n'
    for folder in ("machine", "storage"):
        in_folder = hits(f"src/ritmelli/{folder}/planted_wrapped.py", wrapped)
        assert in_folder == [(3, said[4])]
    typed = 'PLANTED: Final = "_planted_name"\n'
    assert rule.names(typed) == {"_planted_name": ["PLANTED"]}


def test_a_text_joined_from_names_is_read_and_one_with_an_unknown_part_is_not() -> None:
    joined = 'A = "a"\nB = f"{A},1"\nC = f"{D},2"\n'
    assert rule.names(joined) == {"a": ["A"], "a,1": ["B"]}
