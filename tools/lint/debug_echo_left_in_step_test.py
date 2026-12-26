import ast
from pathlib import Path

import debug_echo_left_in_step as rule
import pytest
from run_test import read

WINDOWS = r"""        run: |
          files=$(git diff --name-only "$BASE...$HEAD" -- src/ritmelli/machine/ src/ritmelli/ports/ src/ritmelli/update/ \
            src/ritmelli/app.py filter/ installer/)
          echo "$files"
          if [ -n "$files" ]; then echo run=true; else echo run=false; fi | tee -a "$GITHUB_OUTPUT"
"""
LABELS = r"""          if ((lines < 10)); then want+=(size:XS)
          elif ((lines < 30)); then want+=(size:S)
          elif ((lines < 100)); then want+=(size:M)
          elif ((lines <= 400)); then want+=(size:L)
          else want+=(size:over-400)
          fi
          echo "$lines counted lines: ${want[*]}"
          wanted=$(printf '%s\n' "${want[@]}")
"""
VOICE = r"""      - name: The voice effects in the exe
        shell: powershell
        run: |
          $source = (git ls-files src/ritmelli/features/voice/effects/*.toml | Split-Path -Leaf | Sort-Object) -join ' '
          $exe = (Get-ChildItem dist\ritmelli\_internal\ritmelli\features\voice\effects\*.toml -ErrorAction SilentlyContinue | ForEach-Object Name | Sort-Object) -join ' '
          "the source has: $source; the exe has: $exe"
          if ($exe -ne $source) { throw "the exe has the voice effects '$exe', not '$source'" }
"""
CASES = {
    "#39": (".github/workflows/windows.yml", 26, WINDOWS, 29),
    "#168": (".github/workflows/labels.yml", 53, LABELS, 59),
    "#445": (".github/workflows/build.yml", 110, VOICE, 115),
}
SOMETHING_READS_IT = r"""
          echo "run=$run" >> "$GITHUB_OUTPUT"
          echo "BASE=$BASE" >> "$GITHUB_ENV"
          echo "$lines counted lines: ${want[*]}" | tee -a "$GITHUB_STEP_SUMMARY"
          echo "::error::$file is outside the kind $name"
          echo "::warning::$label is not a label of this repo: create it"
          echo "::notice::$lines counted lines"
          echo "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8  $RUNNER_TEMP/actionlint.tar.gz" | sha256sum -c
          echo "::add-mask::$token"
          {
            echo "$files"

          } >> "$GITHUB_OUTPUT"
          if [ -n "$files" ]; then
            echo "run=$files"
          elif [ -n "$BASE" ]; then
            echo "run=$BASE"
          else
            echo "run=$none"
          fi >> "$GITHUB_OUTPUT"
          while IFS= read -r file; do
            echo "- $file"
          done <<< "$files" | tee -a "$GITHUB_STEP_SUMMARY"
          echo "run=$run" \
            >> "$GITHUB_OUTPUT"
"""
NOTHING_READS_IT = r"""          while IFS= read -r file; do
            echo "$file"
          done < <(git diff --name-only | sort)
"""
POWERSHELL = r"""      - name: The DirectML in the exe
        shell: powershell
        run: |
          "::notice::DirectML.dll: FileVersion $($dll.VersionInfo.FileVersion)"
          "run=$run" >> "$env:GITHUB_OUTPUT"
          $names = @(
            "$env:RUNNER_TEMP\digest.txt"
          )
          $listed = @($names | ForEach-Object {
            "$_ (listed)"
          })
          $names | ForEach-Object {
            "- $_"
          }
          Compress-Archive dist\ritmelli ritmelli.zip `
            -Force
          "dist\ritmelli: $((Get-ChildItem dist\ritmelli -Recurse -File | Measure-Object Length -Sum).Sum) bytes"
          Write-Host "the exe at dist\ritmelli has $manifest"
          Write-Output $files
"""
SHELLS = r"""          "$RUNNER_TEMP/actionlint"
      - name: Freeze
        shell: powershell
        run: installer\build.ps1
      - run: |
          "$RUNNER_TEMP/actionlint"
      - name: actionlint
        shell: bash
        run: |
          "$RUNNER_TEMP/actionlint"
      - name: Freeze again
        shell: pwsh
        run: |
          "$RUNNER_TEMP/actionlint"
"""


def flagged(path: str, first: int, step: str) -> list[int]:
    source = "\n" * (first - 1) + step
    return [line for line, _ in rule.check(Path(path), ast.parse(""), source)]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    path, first, step, line = CASES[pr]
    assert flagged(path, first, step) == [line]
    wanted = sorted([path, ".github/workflows/check.yml"])
    planted = (*wanted, "check.yml", ".github/check.yml")
    assert read(rule.FILES, tmp_path, planted) == wanted


def test_only_an_echo_that_nothing_reads_is_flagged() -> None:
    plain = '          echo run=true\n          echo "tags match ^v[0-9.]+$"\n'
    step = SOMETHING_READS_IT + plain + NOTHING_READS_IT
    assert flagged(".github/workflows/check.yml", 1, step) == [29]


def test_in_powershell_a_string_or_a_write_that_nothing_reads_is_flagged() -> None:
    assert flagged(".github/workflows/build.yml", 1, POWERSHELL) == [13, 17, 18, 19]


def test_a_string_alone_prints_only_in_a_step_of_powershell() -> None:
    assert flagged(".github/workflows/check.yml", 1, SHELLS) == [14]
