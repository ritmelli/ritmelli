import ast
import configparser
import re
import runpy
import subprocess
import tomllib
from pathlib import Path
from unicodedata import normalize

import pytest

TOOLS = Path(__file__).parent
PYTEST_INI = configparser.ConfigParser()
PYTEST_INI.read(TOOLS.parent / "pytest.ini", encoding="utf-8")
COLLECTED = PYTEST_INI["pytest"]["python_files"].split()
PLACES = (
    "mutation/mutate.py",
    "lint/run.py",
    "lint/check_skips_annotated_assignment.py",
    "lint/constant_with_no_reader.py",
    "lint/parameter_only_tests_pass.py",
    "lint/installed_name_as_bare_literal.py",
    "lint/scenarios_past_the_file_limit.py",
    "lint/test_compares_a_constant_with_its_copy.py",
    "lint/line_copied_between_scripts.py",
    "lint/action_no_caller_runs.py",
    "lint/child_process_with_no_time_limit.py",
    "lint/command_scenarios_across_files.py",
    "lint/table_column_with_one_value.py",
    "lint/default_every_call_overrides.py",
    "lint/fake_refuses_a_call_by_its_position.py",
    "lint/test_ignores_a_join_that_ran_out.py",
    "lint/name_a_report_leaves_out.py",
)
LAYOUT = "check_layout.py"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
FAILING = "def test_it():\n    assert False\n"
READS = "isinstance(node, ast.Assign)\n"
SIZE = "def size(n=1):\n    return n\n"
NAMED = 'TASK = "Planted task"\n'
FOUR_COPIES = "def test_it():\n    assert X == 1\n" * 4
WAITS = "subprocess.run([])\n"
ROWS = "for a, b in ((1, 2), (1, 3)): ...\n"
OPENS = "opens = [DEFAULT, OSError]\n"
JOINS = "def test_it():\n    thread.join(5)\n"
FAULT = "fault(error, 'planted')\n"
PLAY = "class Play(Command): ...\n"
FOUR_PLAYS = "def test_it():\n    run(Play())\n" * 4
COPIED = (
    "def test_the_copy_holds_the_same_scenario():\n"
    "    assert sorted({'third': 3, 'first': 1}) == ['first', 'third']\n"
)
DECK = (
    "src/ritmelli/features/deck/play_check.py",
    "src/ritmelli/features/deck/play_test.py",
    "src/ritmelli/features/deck/state_check.py",
)
PLANTED = {
    "pytest.ini": "[pytest]\npython_files = *_check.py\n",
    "kinds.toml": '[[kind]]\nname = "catalog"\npaths = []\n',
    "src/a/same.py": "X = 1\n",
    "src/a/same_test.py": FAILING,
    "src/b/size.py": SIZE,
    "src/b/size_check.py": "from size import size\n\n\ndef test_size():\n    size(2)\n",
    "src/c/one_test.py": COPIED,
    "src/d/two_test.py": COPIED,
    "src/ritmelli/features/deck/play_check.py": FOUR_PLAYS,
    "src/ritmelli/machine/installed.py": NAMED,
    "src/ritmelli/reports/allowlist.py": "PLACES = ''\nPROCESSES = ''\n",
    "src/ritmelli/reports/trace.py": "TYPES_OF_A_CHILD = ''\n",
    "src/ritmelli/storage/legacy/folder.py": "",
    "tools/lint/reads_check.py": READS,
    "tools/lint/reads_check_test.py": "",
}
FOUND = {
    "mutate.changed": [
        "src/a/same.py",
        "src/a/same_test.py",
        "src/b/size.py",
        "src/c/one_test.py",
        "src/d/two_test.py",
        "src/ritmelli/machine/installed.py",
        "src/ritmelli/reports/allowlist.py",
        "src/ritmelli/reports/trace.py",
    ],
    "mutate.survivors": [
        "src/a/same.py:1: <module>: X = 1 -> pass",
        "src/a/same.py:1: <module>: 1 -> 2",
    ],
    "run.rules": ["reads_check_test.py"],
    "check_skips_annotated_assignment": [],
    "constant_with_no_reader": ["src/a/same_test.py"],
    "parameter_only_tests_pass": [
        (1, "only the tests pass n of size anything but 1. Drop the parameter.")
    ],
    "installed_name_as_bare_literal": ["src/a/same_test.py"],
    "scenarios_past_the_file_limit": ["src/ritmelli/features/deck/play_check.py"],
    "test_compares_a_constant_with_its_copy": ["src/b/size_check.py"],
    "line_copied_between_scripts": [
        (
            "src/c/one_test.py:1-2 repeats src/d/two_test.py:1-2."
            " Keep one copy, in a place both files use."
        )
    ],
    "action_no_caller_runs": [
        (1, "only tests read size. Delete it, or add the code that calls it.")
    ],
    "child_process_with_no_time_limit": ["src/a/same_test.py"],
    "command_scenarios_across_files": [
        (1, "4 scenarios of Play across 1 test files, over 3. Cut a repeated one.")
    ],
    "table_column_with_one_value": ["src/b/size_check.py"],
    "default_every_call_overrides": [],
    "fake_refuses_a_call_by_its_position": ["src/b/size_check.py"],
    "test_ignores_a_join_that_ran_out": ["src/b/size_check.py"],
    "name_a_report_leaves_out": ["src/ritmelli/features/deck/play_test.py"],
    "check_layout": [
        f"src/{p}: pytest skips {name}."
        " Name the file *_check.py, or rename the function."
        for p, name in (
            ("a/same_test.py", "test_it"),
            ("c/one_test.py", "test_the_copy_holds_the_same_scenario"),
            ("d/two_test.py", "test_the_copy_holds_the_same_scenario"),
        )
    ],
}
SCANNED = ("src", "installer", "tools")
BY_HAND = ("endswith", "removesuffix", "startswith")
PATTERN = re.compile("test_|_test|_measure")
LEFT_ALONE = {
    "src/ritmelli/kernel/command.py:132: name.endswith(('_test', '_measure'))": (
        "The installed app carries no pytest.ini, and kernel/ is closed."
    ),
}
WRITTEN_BY_HAND = (
    "m.name.endswith(('_test', '_measure'))",
    "p.stem.endswith('_test')",
    "p.stem.endswith('_measure')",
    "path.name.endswith('_test.py')",
    "path.name.removesuffix('_test.py')",
    "path.name.startswith('test_')",
)


@pytest.mark.timeout(10)
def test_each_place_takes_the_test_files_from_a_planted_pytest_ini(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = {f"tools/{p}": (TOOLS / p).read_text("utf-8") for p in (*PLACES, LAYOUT)}
    for where, text in (tools | PLANTED).items():
        (tmp_path / where).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / where).write_text(text, "utf-8")
    for git in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", *git], cwd=tmp_path, capture_output=True, check=True)
    (
        mutate,
        run,
        skips,
        unread,
        params,
        installed,
        scenarios,
        copies,
        copied,
        uncalled,
        waiting,
        commands,
        columns,
        overrides,
        refusals,
        joins,
        unlisted,
    ) = (runpy.run_path(str(tmp_path / "tools" / p)) for p in PLACES)
    with pytest.raises(SystemExit):
        runpy.run_path(str(tmp_path / "tools" / LAYOUT))
    laid_out = capsys.readouterr().out.splitlines()
    changed = sorted(mutate["changed"](tmp_path, EMPTY_TREE))
    rules = [p.name for p in run["rules"](tmp_path / "tools/lint")]
    tests = ("src/a/same_test.py", "src/b/size_check.py")
    assert {
        "mutate.changed": [p for p in changed if p.startswith("src/")],
        "mutate.survivors": mutate["survivors"](tmp_path, "src/a/same.py", {1}, set()),
        "run.rules": [name for name in rules if name.startswith("reads")],
        "check_skips_annotated_assignment": skips["check"](
            Path("tools/lint/reads_check.py"), ast.parse(READS), ""
        ),
        "constant_with_no_reader": [
            p for p in tests if unread["check"](Path(p), ast.parse(FAILING), "")
        ],
        "parameter_only_tests_pass": params["check"](
            Path("src/b/size.py"), ast.parse(SIZE), ""
        ),
        "installed_name_as_bare_literal": [
            p for p in tests if installed["check"](Path(p), ast.parse(NAMED), "")
        ],
        "scenarios_past_the_file_limit": [
            p for p in DECK if scenarios["check"](Path(p), ast.parse(FOUR_COPIES), "")
        ],
        "test_compares_a_constant_with_its_copy": [
            p for p in tests if copies["check"](Path(p), ast.parse(FOUR_COPIES), "")
        ],
        "line_copied_between_scripts": copied["FOUND"],
        "action_no_caller_runs": uncalled["check"](
            Path("src/b/size.py"), ast.parse(SIZE), ""
        ),
        "child_process_with_no_time_limit": [
            p for p in tests if waiting["check"](Path(p), ast.parse(WAITS), "")
        ],
        "command_scenarios_across_files": commands["check"](
            Path("src/ritmelli/features/deck/play.py"), ast.parse(PLAY), ""
        ),
        "table_column_with_one_value": [
            p for p in tests if columns["check"](Path(p), ast.parse(ROWS), "")
        ],
        "default_every_call_overrides": overrides["FOUND"],
        "fake_refuses_a_call_by_its_position": [
            p for p in tests if refusals["check"](Path(p), ast.parse(OPENS), "")
        ],
        "test_ignores_a_join_that_ran_out": [
            p for p in tests if joins["check"](Path(p), ast.parse(JOINS), "")
        ],
        "name_a_report_leaves_out": [
            p for p in DECK if unlisted["check"](Path(p), ast.parse(FAULT), "")
        ],
        "check_layout": laid_out,
    } == FOUND


def test_places_holds_each_tool_that_reads_python_files() -> None:
    tools = [p for p in TOOLS.rglob("*.py") if not any(map(p.match, COLLECTED))]
    readers = [p for p in tools if "python_files" in p.read_text("utf-8")]
    found = sorted(p.relative_to(TOOLS).as_posix() for p in readers)
    assert found == sorted((*PLACES, LAYOUT))


def test_ruff_exempts_as_tests_the_files_pytest_collects() -> None:
    collected = [f"**/{p}" for p in COLLECTED]
    ruff = tomllib.loads((TOOLS.parent / "ruff.toml").read_text("utf-8"))
    ignores = ruff["lint"]["per-file-ignores"]
    exempt = sorted(
        glob for glob, codes in ignores.items() if codes == ignores.get(collected[0])
    )
    assert exempt == sorted(collected)


def by_hand(call: ast.Call) -> bool:
    if not isinstance(call.func, ast.Attribute) or call.func.attr not in BY_HAND:
        return False
    return any(
        PATTERN.search(str(node.value))
        for arg in call.args
        for node in ast.walk(arg)
        if isinstance(node, ast.Constant)
    )


def hand_written_calls(source: str) -> list[ast.Call]:
    normalized = normalize("NFKC", source)
    if not any(name in normalized for name in BY_HAND):
        return []
    return [
        call
        for call in ast.walk(ast.parse(source))
        if isinstance(call, ast.Call) and by_hand(call)
    ]


def test_no_code_writes_a_test_file_pattern_by_hand() -> None:
    root = TOOLS.parent
    files = [p for f in SCANNED for p in (root / f).rglob("*")]
    paths = sorted(p for p in files if p.suffix in (".py", ".spec"))
    found = [
        f"{path.relative_to(root).as_posix()}:{call.lineno}: {ast.unparse(call)}"
        for path in paths
        for call in hand_written_calls(path.read_text("utf-8-sig"))
    ]
    calls = [c for t in WRITTEN_BY_HAND for c in hand_written_calls(t)]
    assert [ast.unparse(c) for c in calls] == list(WRITTEN_BY_HAND)
    assert {
        f: LEFT_ALONE.get(f, "Read python_files in pytest.ini.") for f in found
    } == LEFT_ALONE
