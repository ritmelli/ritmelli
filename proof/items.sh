# Items 2 to 7, from the root of a tree that is the head of the PR plus proof/. On Windows it runs in Git Bash.
set -u
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
PROVED=28ae0f437e99ef102629cfecffb680a68b82a34e
BASE=$(git merge-base origin/main "$PROVED")
echo "== $(uname -sr), $(uv run python -V); the PR leaves main at $BASE; main is $(git rev-parse origin/main)"
echo "== what this tree adds to $PROVED"
git diff --stat "$PROVED" HEAD
git status --short
git diff --quiet "$PROVED" -- src installer && echo "src and installer are those of the head"
bad=0
echo "== ITEMS 2 TO 6, THE HEAD"
uv run python proof/round_fault.py head; code=$?
echo "HEAD exit $code"; [ $code = 0 ] || bad=1
T=$(mktemp -d)
for tree in "$BASE" origin/main; do
  echo "== ITEMS 2, 3 AND 5, THE BASE: $tree"
  git worktree add -q --detach "$T/base" "$tree"
  P="$T/base/src"
  if command -v cygpath > /dev/null; then P=$(cygpath -m "$P"); fi
  PYTHONPATH="$P" uv run python proof/round_fault.py base; code=$?
  echo "BASE exit $code"; [ $code = 0 ] || bad=1
  git worktree remove --force "$T/base"
done
rmdir "$T"
echo "== ITEM 7"
uv run python proof/plants.py; code=$?
echo "ITEM 7 exit $code"; [ $code = 0 ] || bad=1
echo "== ALL $([ $bad = 0 ] && echo OK || echo WRONG)"
exit $bad
