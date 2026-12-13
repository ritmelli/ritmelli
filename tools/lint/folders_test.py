import ast
from pathlib import Path
from unittest import mock

import constant_with_no_reader
import parameter_only_tests_pass
import pytest

SIZE = "def size(n: int = 1) -> int:\n    return n\n"
CALLER = "import size\n\nsize.size(2)\nsize.size()\n"


@pytest.mark.parametrize("folder", ["installer", "tools"])
def test_a_reader_and_callers_in_a_folder_of_scripts_count(
    folder: str, tmp_path: Path
) -> None:
    for where, text in {"src/size.py": SIZE, f"{folder}/caller.py": CALLER}.items():
        (tmp_path / where).parent.mkdir()
        (tmp_path / where).write_text(text, "utf-8")
    where, tree = Path("src/size.py"), ast.parse(SIZE)
    with mock.patch.object(parameter_only_tests_pass, "ROOT", tmp_path):
        calls = parameter_only_tests_pass.index()
    with mock.patch.object(parameter_only_tests_pass, "CALLS", calls):
        unpassed = parameter_only_tests_pass.check(where, tree, SIZE)
    read = constant_with_no_reader.read_elsewhere(tmp_path)
    with mock.patch.object(constant_with_no_reader, "READ", read):
        unread = constant_with_no_reader.check(where, tree, SIZE)
    assert (unpassed, unread) == ([], [])
