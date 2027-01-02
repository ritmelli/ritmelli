import ast
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
import run
from run_test import RULE, SOURCES, TEST, plant

LINTED = (
    *SOURCES,
    "tools/lint/planted_again.py",
    "tools/lint/planted_again_test.py",
    "tools/lint/planted_call.py",
    "tools/lint/planted_call_test.py",
)
AGAIN = """import ast
from pathlib import Path

FILES = "src/*.py"
PATHS = Path(__file__).resolve().parents[2].rglob("*.py")
TREES = [ast.parse(path.read_text("utf-8")) for path in PATHS]


def check(path, tree, source):
    return [(1, f"shared: {ast.parse(source) is tree and tree in TREES}")]
"""
COLLECTS = """def check(path, tree, source):
    return [(1, f"collects: {__import__('gc').isenabled()}")]
"""
TEXT = "x = 1\nplant(x)\n"
TIMEOUT = 10.0


def test_each_text_is_parsed_once_also_when_a_rule_asks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lint = plant(tmp_path, RULE, TEST) / "tools" / "lint"
    (lint / "planted_again.py").write_text(AGAIN, "utf-8")
    (lint / "planted_again_test.py").write_text(TEST, "utf-8")
    with mock.patch.object(ast, "parse", wraps=ast.parse) as parse:
        assert run.main(tmp_path) == 1
    texts = [call.args[0] for call in parse.call_args_list]
    assert sorted(texts) == sorted({(tmp_path / p).read_text("utf-8") for p in LINTED})
    calls = [f"{s}:2: planted-call: a planted call" for s in SOURCES]
    out = capsys.readouterr().out.splitlines()
    assert out == ["src/a.py:1: planted-again: shared: True", *calls]


def test_a_parse_with_more_arguments_goes_straight() -> None:
    with run.shared_trees():
        assert isinstance(ast.parse("1"), ast.Module)
        assert isinstance(ast.parse("1", "<unknown>", "eval"), ast.Expression)
        assert isinstance(ast.parse("1", mode="eval"), ast.Expression)


def test_each_walk_of_a_module_gives_the_same_nodes_in_the_same_order() -> None:
    plain = [type(node) for node in ast.walk(ast.parse(TEXT))]
    with mock.patch.object(ast, "walk", wraps=ast.walk) as walk, run.shared_trees():
        tree = ast.parse(TEXT)
        nodes = list(ast.walk(tree))
        assert next(ast.walk(tree)) is tree
        assert list(ast.walk(tree)) == nodes
        assert [type(node) for node in nodes] == plain
        assert list(ast.walk(tree.body[1])) == list(ast.walk(tree.body[1]))
    asked = [call.args[0] for call in walk.call_args_list]
    assert asked == [tree, tree.body[1], tree.body[1]]


def test_the_text_of_a_node_is_made_once() -> None:
    node = ast.parse(TEXT).body[1]
    made = mock.patch.object(ast, "unparse", wraps=ast.unparse)
    with made as unparse, run.shared_trees():
        assert [ast.unparse(node), ast.unparse(node)] == ["plant(x)", "plant(x)"]
    unparse.assert_called_once_with(node)


def test_ast_is_as_before_after_main_also_when_a_file_does_not_parse(
    tmp_path: Path,
) -> None:
    before = ast.parse, ast.walk, ast.unparse
    root = plant(tmp_path, RULE, TEST)
    assert run.main(root) == 1
    assert (ast.parse, ast.walk, ast.unparse) == before
    (root / "src" / "a.py").write_text("plant(\n", "utf-8")
    with pytest.raises(SyntaxError, match=r"a\.py"):
        run.main(root)
    assert (ast.parse, ast.walk, ast.unparse) == before


@pytest.mark.timeout(10)
def test_the_collector_is_off_while_the_rules_run(tmp_path: Path) -> None:
    root = plant(tmp_path, COLLECTS, TEST)
    for name in ("pytest.ini", "tools/lint/run.py"):
        shutil.copyfile(run.ROOT / name, root / name)
    done = subprocess.run(
        [sys.executable, root / "tools" / "lint" / "run.py"],
        capture_output=True,
        encoding="utf-8",
        timeout=TIMEOUT,
    )
    assert "src/a.py:1: planted-call: collects: False\n" in done.stdout
