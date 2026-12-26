# Items 1 to 3, on Linux, from the root of a tree that is the head of the PR plus proof/.
set -u
PROVED=fcd5b73d93fb3d30d7cabb54c83009c73442b040
echo "== $(uname -sr), $(uv run python -V), main is $(git log -1 --format='%H' origin/main)"
echo "== what this tree adds to $PROVED"
git diff --stat "$PROVED" HEAD
git status --short
echo "== ITEM 1"
uv run pytest -v -rs src/ritmelli/machine/mic_setup_result_test.py src/ritmelli/machine/mic_check_start_test.py src/ritmelli/machine/mic_check_test.py src/ritmelli/diagnostics/trace_test.py
echo "ITEM 1 exit $?"
echo "== ITEM 2"
uv run python proof/plants.py
echo "ITEM 2 exit $?"
echo "== ITEM 3"
T=$(mktemp -d)
git worktree add -q --detach "$T/main" origin/main
git worktree add -q --detach "$T/fork" "$(git merge-base origin/main "$PROVED")"
git worktree add -q --detach "$T/head" "$PROVED"
git worktree add -q --detach "$T/dropped" "$PROVED"
sed -i '/^        failed += refused$/d' "$T/dropped/src/ritmelli/machine/mic_check.py"
git -C "$T/dropped" diff -U0 | grep '^[-+] '
for tree in main fork head dropped; do
  echo "-- $tree: $(git -C "$T/$tree" rev-parse HEAD), $(PYTHONPATH="$T/$tree/src" uv run python -c 'import ritmelli.machine.mic_check as m; print(m.__file__)')"
  PYTHONPATH="$T/$tree/src" uv run python proof/same_on_main.py > "$T/$tree.txt" 2> "$T/$tree.err"
  echo "exit $?, $(wc -l < "$T/$tree.txt") lines, sha256 $(sha256sum < "$T/$tree.txt" | cut -c1-16)"
  cat "$T/$tree.err"
done
cat "$T/head.txt"
cmp "$T/main.txt" "$T/head.txt" && echo "main and head: the same"
cmp "$T/fork.txt" "$T/head.txt" && echo "the fork point and head: the same"
echo "control, the second refusal dropped from the head:"
diff "$T/head.txt" "$T/dropped.txt"
for tree in main fork head dropped; do git worktree remove --force "$T/$tree"; done
rm -r "$T"
