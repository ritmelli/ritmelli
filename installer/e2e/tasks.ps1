# Throwaway: the four test files of the page folder, three times, and then the tool itself.
$failed = 0
foreach ($time in 1..3) {
  uv run pytest -v --durations=0 tools/page_test.py tools/commit_files_test.py tools/new_folder_move_test.py src/ritmelli/transports/hosted_test.py
  if ($LASTEXITCODE -ne 0) { $failed = 1 }
}
.venv\Scripts\python.exe proof\tool_run.txt "$env:RUNNER_TEMP\tool"
if ($LASTEXITCODE -ne 0) { $failed = 1 }
exit $failed
