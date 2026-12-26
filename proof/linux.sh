# Items 1 to 3, on Linux, from the root of a tree that is the head of the PR plus proof/.
set -u
PROVED=add019339a059a57767f959e32f29c862b59522a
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
git worktree add -q --detach "$T/swallowed" "$PROVED"
sed -i '/^        failed += refused$/d' "$T/dropped/src/ritmelli/machine/mic_check.py"
sed -i 's/^        record(found\["silent"\])$/        with contextlib.suppress(OSError):\n            record(found["silent"])/' "$T/swallowed/src/ritmelli/machine/mic_check.py"
for tree in dropped swallowed; do echo "-- the control $tree"; git -C "$T/$tree" diff -U0 | grep '^[-+] '; done
for script in same_on_main registry_refuses; do
  echo "== ITEM 3, $script"
  for tree in main fork head dropped swallowed; do
    echo "-- $tree: $(git -C "$T/$tree" rev-parse HEAD), $(PYTHONPATH="$T/$tree/src" uv run python -c 'import ritmelli.machine.mic_check as m; print(m.__file__)')"
    PYTHONPATH="$T/$tree/src" uv run python proof/$script.py > "$T/$tree.$script.txt" 2> "$T/$tree.$script.err"
    echo "exit $?, $(wc -l < "$T/$tree.$script.txt") lines, sha256 $(sha256sum < "$T/$tree.$script.txt" | cut -c1-16)"
    cat "$T/$tree.$script.err"
  done
  echo "-- printed on the head"
  cat "$T/head.$script.txt"
  cmp "$T/main.$script.txt" "$T/head.$script.txt" && echo "$script: main and head: the same"
  cmp "$T/fork.$script.txt" "$T/head.$script.txt" && echo "$script: the fork point and head: the same"
done
echo "control, the second refusal dropped from the head:"
diff "$T/head.same_on_main.txt" "$T/dropped.same_on_main.txt"
echo "control, the error of the registry swallowed on the head:"
diff "$T/head.registry_refuses.txt" "$T/swallowed.registry_refuses.txt"
for tree in main fork head dropped swallowed; do git worktree remove --force "$T/$tree"; done
rm -r "$T"
