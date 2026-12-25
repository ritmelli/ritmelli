#!/usr/bin/env bash
# Items 1, 4, 5 and 9 on Linux, and the plants of item 8 that they must catch.
set -u
export TZ=America/Sao_Paulo
code=src/ritmelli/transports/run_log.py
work=$(mktemp -d)
wrong=0
fail() { echo "WRONG: $1"; wrong=1; }
undo() { git checkout -q HEAD -- src; git diff --quiet HEAD -- src || fail "the plant was not undone"; }
stack() {
  uv run python proof/ended.py 2> "$work/plain"
  uv run python proof/ended.py "$1"
  local exit=$?
  echo "exit code $exit"
  cat "$1/run.err"
  [ "$exit" = 1 ] || return 1
  if grep -qvE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}-03:00 ' "$1/run.err"; then echo "a line has no time"; return 1; fi
  cut -c27- "$1/run.err" | diff "$work/plain" - > "$work/diff" || { echo "run.err is not the stack of $(wc -l < "$work/plain") lines"; return 1; }
  echo "run.err is the whole stack, $(wc -l < "$work/plain") lines, each with its time"
}
tests() { uv run pytest -q -p no:cacheprovider src/ritmelli/transports/run_log_test.py src/ritmelli/transports/run_test.py; }

echo "head under test: $(git rev-parse HEAD) $(git log -1 --format=%s)"; uname -sr; uv run python --version; nproc; uptime
git diff --stat 78a37e5448b52646df0622c197c75fb248c3ef8b HEAD -- . ':!proof' ':!.github/workflows/proof.yml'

echo "== item 1"
tests || fail "item 1"
echo "== item 4, five times"
for n in 1 2 3 4 5; do uv run python proof/stuck.py "$work/stuck$n" || fail "item 4, run $n"; done
echo "== item 5"
stack "$work/ended" || fail "item 5"
echo "== item 9"
uv run python proof/home.py "$work/home" || fail "item 9"

echo "== plant no-offset: the tests of item 1 must fail"
uv run python proof/plant.py no-offset && git diff -U0 HEAD -- "$code" | tail -2
tests | tail -12; [ "${PIPESTATUS[0]}" = 1 ] || fail "the plant no-offset passed"
undo
echo "== plant direct: item 4 must fail"
uv run python proof/plant.py direct && git diff -U0 HEAD -- "$code" | grep '^[+-] '
uv run python proof/stuck.py "$work/direct"; [ $? = 1 ] || fail "the plant direct passed"
undo
echo "== plant no-atexit, not in the card: item 5 must fail"
uv run python proof/plant.py no-atexit
stack "$work/noatexit" && fail "the plant no-atexit passed"
undo
for name in no-import each-failure; do
  echo "== plant $name, not in the card: item 9 must fail"
  uv run python proof/plant.py $name && git diff -U0 HEAD -- src | grep '^[+-]'
  uv run python proof/home.py "$work/$name"; [ $? = 1 ] || fail "the plant $name passed"
  undo
done
echo "== the tests again, with every plant undone"
tests | tail -3
rm -rf "$work"
echo "LINUX: wrong=$wrong"
exit $wrong
