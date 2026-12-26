set -u
export PYTHONPATH=proof:src
git rev-parse HEAD^ ; git hash-object src/ritmelli/ports/win_volume/run.py
echo "=== verifier absences"; uv run python proof/all_absences.py; echo "exit $?"
echo "=== author absences, some rows"
for t in head base; do
  if [ $t = base ]; then cp proof/base_run.py src/ritmelli/ports/win_volume/run.py; fi
  for a in "half leaves 2" "half leaves 4" "half leaves 7" "half leaves 9.5" "half leaves 12" "none leaves 7" "two leaves 6" "other leaves 6" "alike leaves 6"; do uv run python proof/author_absence.py $t $a & done; wait
done
git checkout -q -- src/ritmelli/ports/win_volume/run.py
echo "=== scenarios with the skip mark off"
sed -i '/^pytestmark/d' src/ritmelli/ports/win_volume/volume_test.py src/ritmelli/ports/win_volume/run_test.py
T="src/ritmelli/ports/win_volume/volume_test.py src/ritmelli/ports/win_volume/run_test.py"
PYTHONPATH=proof PYTEST_ADDOPTS="-p winstand" uv run pytest -v --timeout=10 $T 2>&1 | grep -E "PASSED|FAILED|SKIPPED|passed|failed"
cp proof/base_run.py src/ritmelli/ports/win_volume/run.py
PYTHONPATH=proof PYTEST_ADDOPTS="-p winstand" uv run pytest -v --timeout=10 $T 2>&1 | grep -E "PASSED|FAILED|SKIPPED|passed|failed|^E "
