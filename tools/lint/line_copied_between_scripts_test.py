import ast
from pathlib import Path
from textwrap import dedent

import line_copied_between_scripts as rule
import pytest

E2E = "installer/e2e"
WRITE = (
    "$write = 0x2 -bor 0x4 -bor 0x10 -bor 0x100 -bor 0x10000 -bor 0x40000 -bor 0x80000"
    " -bor 0x10000000 -bor 0x40000000"
)
HOOK = "Remove-ItemProperty -LiteralPath $HookKey -Name Manifesto, Chave, SoHttps"
END = "foreach ($t in $Tasks) { Invoke-Tool schtasks.exe /end, /tn, $t | Out-Null }"
WAIT = "if (-not (Wait-Until 1800 { -not (Get-Busy $app) })) {"
STILL = "  throw \"still running after 30 min, not stopped: $((Get-Busy $app).Name -join ', ')."
R11 = [HOOK, END, WAIT, f'{STILL} Call the owner."', "}"]
LATER = f'{STILL} Run the finish again later."'
FINISH = [f"{HOOK} -ErrorAction SilentlyContinue", END, WAIT, LATER, "}"]
OCCURRENCES = {
    "#120": (
        {f"{E2E}/machine_setup.ps1": (67, [WRITE]), f"{E2E}/tasks.ps1": (23, [WRITE])},
        (f"{E2E}/machine_setup.ps1:67", f"{E2E}/tasks.ps1:23"),
    ),
    "#144": (
        {f"{E2E}/crossing.ps1": (327, R11), f"{E2E}/crossing_photo.ps1": (301, FINISH)},
        (f"{E2E}/crossing.ps1:328-329", f"{E2E}/crossing_photo.ps1:302-303"),
    ),
}
STEPS = [
    "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    "        with:",
    "          persist-credentials: false",
    "      - uses: astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2",
    "        run: |",
    "          re='^Kind: ([^[:space:]]+)$'",
]
MATCH = "[[ $(head -n 1 <<< \"$BODY\" | tr -d '\\r') =~ $re ]]"
KIND_LINE = {
    "#168": {
        ".github/workflows/budget.yml": (45, [*STEPS, f"{MATCH} || exit 1"]),
        ".github/workflows/labels.yml": (36, [*STEPS, f"if {MATCH}; then kind=1; fi"]),
    },
}
HEADER = [
    "#Requires -RunAsAdministrator",
    "$ErrorActionPreference = 'Stop'",
    "$ProgressPreference = 'SilentlyContinue'",
]
PYTHON = [
    'if ($LASTEXITCODE -ne 0) { throw "python exited with $LASTEXITCODE" }',
    "} finally {",
    "}",
]
BY_CHANCE = {
    f"{E2E}/protected_verdict.ps1": (1, [*HEADER, "uv run $code", *PYTHON]),
    f"{E2E}/tasks.ps1": (1, [*HEADER, "uv run $code @arguments", *PYTHON]),
    "installer/build.ps1": (1, [WRITE, "}", WRITE]),
}
DUMPBIN = (
    r"$dumpbin = & $vswhere -latest -products * -find"
    r" 'VC\Tools\MSVC\**\bin\Hostx64\x64\dumpbin.exe' | Select-Object -First 1"
)


def plant(root: Path, files: dict[str, tuple[int, list[str]]]) -> list[str]:
    for where, (line, texts) in files.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        pad = "" if where.endswith(".py") else "  "
        text = "\n" * (line - 1) + "".join(f"{pad}{t}\n" for t in texts)
        text = text if pad else dedent(text)
        (root / where).write_text(text, "utf-8", newline="\r\n")
    return sorted(rule.copies(rule.scripts(root)))


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    files, places = OCCURRENCES[pr]
    assert plant(tmp_path, files) == [rule.MESSAGE.format(*places)]


def test_one_kind_line_and_the_yaml_around_it_pass(tmp_path: Path) -> None:
    assert plant(tmp_path, KIND_LINE["#168"]) == []


def test_settings_an_idiom_and_a_copy_in_one_script_pass(tmp_path: Path) -> None:
    assert plant(tmp_path, BY_CHANCE) == []


def test_the_lines_of_a_workflow_step_are_script_lines(tmp_path: Path) -> None:
    files = {
        ".github/workflows/windows.yml": (70, ["        run: |", DUMPBIN, "}", WRITE]),
        "filter/apo/check_dll.ps1": (3, [DUMPBIN, "}", WRITE]),
    }
    places = (".github/workflows/windows.yml:71-73", "filter/apo/check_dll.ps1:3-5")
    assert plant(tmp_path, files) == [rule.MESSAGE.format(*places)]


def test_it_reports_on_its_own_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rule, "FOUND", ["a copy"])
    empty, own = ast.parse(""), Path("tools/lint/line_copied_between_scripts.py")
    assert rule.check(own, empty, "") == [(1, "a copy")]
    assert rule.check(Path("tools/lint/run.py"), empty, "") == []
