#!/bin/bash
# all.sh [base]: from the root of a clone, after `uv sync`. Runs each script and the storage tests on the
# commit of now and on the base, all at the same time. The base is the merge base with main when none is given.
# ONLY=orders runs the drawn orders alone, and ONLY=rest all but them: two machines can share the work.
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
base=$(git rev-parse "${1:-$(git merge-base origin/main HEAD)}")
mkdir "$work/parts"
git worktree add -q --detach "$work/base" "$base"
trap 'git worktree remove --force "$work/base"; rm -rf "$work"' EXIT
tests=$(git diff --name-only --diff-filter=AM "$base" HEAD -- 'src/ritmelli/storage/*_test.py')
for test in $tests; do cp "$test" "$work/base/$test"; done
echo "head $(git rev-parse --short HEAD), base ${base:0:9}"
{
  for side in "head $PWD/src" "base $work/base/src"; do
    read -r name code <<< "$side"
    for first in 1000 2000 3000; do echo "orders-$name-$first $code python $here/orders.py $first 1000"; done
    echo "holds-$name $code python $here/holds.py"
    echo "held-$name $code python $here/held.py"
  done
  echo "tests-head $PWD/src pytest -q -p no:cacheprovider src/ritmelli/storage"
  [ -z "$tests" ] || echo "changed-tests-base $work/base/src pytest -q -p no:cacheprovider $(printf "$work/base/%s " $tests)"
} | case "${ONLY:-all}" in orders) grep "^orders-" ;; rest) grep -v "^orders-" ;; *) cat ;; esac |
  PARTS=$work/parts xargs -P "$(nproc)" -L 1 bash -c 'name=$0; code=$1; shift; PYTHONPATH=$code uv run --no-sync "$@" > "$PARTS/$name" 2>&1; echo "exit $?" >> "$PARTS/$name"'
for part in "$work"/parts/*; do
  echo "== ${part##*/}"
  grep -E '^(DIFF|WRONG|FAILED|ERROR|Traceback|exit|     (held, )?real|[0-9]+ (cases|orders|wrong|passed|failed))' "$part"
done
