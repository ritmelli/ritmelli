#!/bin/bash
set -u
cd ~/rn
PY=$PWD/.venv/bin/python
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export OUT=/tmp/m40p7849-out SEEDS=/tmp/m40p7849-seeds
B=/tmp/m40p7849-base
S=$SEEDS
O=$OUT
rm -rf "$O" "$S" "$B"; mkdir -p "$O" proof/proto/fonts
cleanup() {
  git checkout -q -- ui
  git worktree remove --force "$B" 2>/dev/null
  rm -rf "$B" "$S" proof/proto/fonts
  git worktree prune
}
trap cleanup EXIT

echo "SNAPSHOT $(git rev-parse HEAD) PARENT $(git rev-parse HEAD^) ORIGIN-MAIN $(git rev-parse origin/main)"
echo "SNAPSHOT-ONLY-PROOF $(git diff --name-only HEAD^ HEAD | grep -vc '^proof/') non-proof files"
echo "CHROME $(google-chrome --version 2>/dev/null) | NODE $(node --version 2>/dev/null) NPM $(npm --version 2>/dev/null)"
echo "LOAD $(cat /proc/loadavg) CPUS $(nproc)"
ps -eo pid,pcpu,etimes,args --sort=-pcpu | head -6
cp ui/src/fonts/Inter-latin.woff2 ui/src/fonts/Inter-latin-ext.woff2 proof/proto/fonts/
timeout 30 $PY proof/mkseeds.py "$S"

shot() { local name=$1; shift; echo "=== SHOT $name :: $*"; timeout 120 $PY tools/shot.py "$@"; echo "=== RC $name $?"; }
probe() { echo "=== PROBE $*"; timeout 400 $PY proof/probe.py "$@"; echo "=== RC probe $1 $2 $?"; }

i3_line() { shot "i3-$1-$2" --seed $S/fila.json --role pc --size $2 --click '#dock .queue' --expect-style '#queue:display=flex' \
  --expect '#queue .section=Up next' --click '#queue .clear' --expect '#queue dialog=Clear the tracks you chose?' \
  --click '#queue dialog [value=yes]' --expect '#notice=Cleared the tracks you chose.' --expect '#dock .queue=Queue (1)' \
  --expect '#queue=Nine'; }
i4_line() { shot "i4-$1" --seed $S/fila.json --role pc --size 1366x768 --click '#dock .queue' \
  --expect-style '#queue .shuffle[aria-pressed=false]:display=grid' --click '#queue .shuffle' \
  --expect-style '#queue .shuffle[aria-pressed=true]:display=grid' --send pc remove '{"qid": "q1"}' \
  --expect-style '#queue .shuffle:display=none'; }
i5_keys() { shot "i5-keys-$1" --seed $S/fila.json --role pc --size 1366x768 --key Space \
  --expect-style '#dock:not([data-pausing]):display=flex' --key Space --expect-style '#dock[data-pausing]:display=flex' \
  --click '#search .pill' --key Escape --wait 400 --expect-style '#dock[data-pausing]:display=flex' --key Escape \
  --expect-style '#dock:not([data-pausing]):display=flex'; }
i5_search() { shot "i5-search-$1" --seed $S/fila.json --role pc --size 1366x768 --click '#search .pill' --key Tab --key Space \
  --wait 400 --expect-style '#dock[data-pausing]:display=flex'; }
i5_devices() { shot "i5-devices-$1" --seed $S/fila.json --role pc --size 1366x768 --click '#devices > .open' --key Space \
  --wait 400 --expect-style '#dock[data-pausing]:display=flex'; }
i5_um() { shot "i5-um-$1" --seed $S/um.json --role pc --size 1366x768 --expect '#dock=Ready to play' --key Space --wait 1500 \
  --expect '#hero=One'; }
i5_vazio() { shot "i5-vazio-$1" --seed $S/vazio.json --role pc --size 1366x768 --key Space \
  --expect-style '#search[data-open]:display=contents'; }
i6_desk() { shot "i6-desk-$1" --seed $S/salva.json --role pc --size 1366x768 --click '#dock .queue' --expect '#queue .save=Saved' \
  --expect-style '#queue .save[aria-disabled=true]:cursor=default'; }
i6_phone() { shot "i6-phone-$1" --seed $S/salva.json --role phone --size 390x844 --touch --click '#buttons [data-pane=queue]' \
  --expect '#queue .save=Saved' --expect-style '#queue .save[aria-disabled=true]:cursor=default'; }
i7_desk() { shot "i7-desk-$1" --seed $S/vazio.json --role pc --size 1366x768 --click '#dock .queue' \
  --expect '#queue .first=In the search, use + Queue to choose what plays next.' --expect '#queue .first=Search for music' \
  --expect-style '#queue .empty:display=none' --click '#queue .first button' \
  --expect-style '#search[data-open]:display=contents' --expect-style '#queue:display=none'; }
i7_phone() { shot "i7-phone-$1" --seed $S/vazio.json --role phone --size 390x844 --click '#buttons [data-pane=queue]' \
  --expect '#queue=The queue is empty.'; }
i8_line() { shot "i8-$1" --seed $S/fila.json --role pc --size 1366x768 --click '#dock .queue' \
  --expect-style '#queue h2:color=rgb(245, 247, 252)' --expect-style '#queue .autoplay > span:color=rgb(245, 247, 252)' \
  --expect-style '#queue .title:color=rgb(245, 247, 252)'; }
i9_line() { shot "i9-$1-$2" --seed $S/cheia.json --role pc --size $2 --click '#hero .save' --expect '#notice=Removed from the shelf' \
  --click '#dock .queue'; }
i12_tall() { shot "i12-tall-$1" --seed $S/tall.json --role pc --size 1280x820 --expect-style '#hero .waves:height=50px'; }
i12_low() { shot "i12-low-$1" --seed $S/fila.json --role pc --size 1366x620 --expect-style '#hero .hero-cover:width=268px'; }
i13_line() { shot "i13-$1" --seed $S/crossing.json --role pc --size 1280x820 --expect '#hero .incoming=Album Two'; }

items() {
  echo "##### ITEM 2"
  timeout 300 $PY tools/ui.py > /tmp/m40p7849-ui.out 2>&1; rc=$?
  echo "UI-PY rc=$rc lacks-lines=$(grep -c 'lacks' /tmp/m40p7849-ui.out)"; grep -E "lacks|error|Error|warning" /tmp/m40p7849-ui.out | head -5; tail -3 /tmp/m40p7849-ui.out
  echo "##### ITEM 3"; i3_line head 1366x768; i3_line head 720x540; probe item3 head
  echo "##### ITEM 4"; i4_line head; probe item4 head
  echo "##### ITEM 5"; probe item5 head; i5_keys head; i5_search head; i5_devices head; i5_um head; i5_vazio head
  echo "##### ITEM 6"; i6_desk head; i6_phone head; probe item6 head
  echo "##### ITEM 7"; i7_desk head; i7_phone head
  echo "##### ITEM 8"; i8_line head
  echo "##### ITEM 9"
  echo "LOAD $(cat /proc/loadavg)"; ps -eo pid,pcpu,etimes,args --sort=-pcpu | head -4
  for n in 1 2 3 4 5 6 7 8; do i9_line run$n 1366x768; done
  for n in 1 2 3 4 5 6 7 8; do i9_line run$n 720x540; done
  probe item9 head; probe item9top head
  echo "##### ITEM 10 12"; probe item10 head; i12_tall head; i12_low head
  echo "##### ITEM 11"; probe item11 head
  echo "##### ITEM 13"; i13_line head
  echo "##### ITEM 15"; probe item15 head
  echo "##### ITEM 14 HEAD"
  for size in 1366x768 740x838; do
    shot "i14-head-$size" --seed $S/fila.json --role pc --size $size --click '#dock .queue' --wait 400 --out $O/i14-head-$size.png
  done
  echo "##### UI SHOTS HEAD"
  smallest=$($PY -c "from ritmelli.ports.window.run import SMALLEST; print('%dx%d' % SMALLEST)")
  for size in 1366x768 1920x1080 "999x${smallest#*x}" "$smallest"; do shot "ui-desk-head-$size" --seed ui/shots/desk.json --role pc --size $size; done
  for size in 1366x768 1920x1080 390x844; do shot "ui-phone-head-$size" --seed ui/shots/phone.json --role phone --size $size; done
  echo "##### BASE"
  git worktree add -q --detach "$B" origin/main && echo "BASE $(git -C "$B" rev-parse HEAD)"
  (cd "$B" && PYTHONPATH=$B/src $PY -c "import ritmelli.transports.screen as s; print('BASE-IMPORT', s.__file__)")
  for size in 1366x768 740x838; do
    echo "=== SHOT i14-base-$size"
    (cd "$B" && PYTHONPATH=$B/src timeout 120 $PY tools/shot.py --seed $S/fila.json --role pc --size $size --click '#dock .queue' --wait 400 --out $O/i14-base-$size.png)
    echo "=== RC i14-base-$size $?"
  done
  for size in 1366x768 1920x1080 "999x${smallest#*x}" "$smallest"; do
    echo "=== SHOT ui-desk-base-$size"; (cd "$B" && PYTHONPATH=$B/src timeout 120 $PY tools/shot.py --seed ui/shots/desk.json --role pc --size $size); echo "=== RC ui-desk-base-$size $?"
  done
  echo "##### PNG"
  (cd "$O" && sha256sum *.png)
}

withkey() {
  echo "##### WITH THE KEY OF MAIN"
  git show origin/main:ui/src/pieces/shelf/texts.toml > ui/src/pieces/shelf/texts.toml
  git diff --stat HEAD -- ui; git diff HEAD -- ui | grep '^[+-][^+-]'
  i3_line key 1366x768; i3_line key 720x540; i4_line key; i5_keys key; i5_search key; i5_devices key; i5_um key; i5_vazio key
  i6_desk key; i6_phone key; i7_desk key; i7_phone key; i8_line key
  i9_line key 1366x768; i9_line key 720x540; i12_tall key; i12_low key; i13_line key
  for size in 1366x768 740x838; do shot "i14-key-$size" --seed $S/fila.json --role pc --size $size --click '#dock .queue' --wait 400; done
  for size in 1366x768 1920x1080 999x540 720x540; do shot "ui-desk-key-$size" --seed ui/shots/desk.json --role pc --size $size; done
  for size in 1366x768 1920x1080 390x844; do shot "ui-phone-key-$size" --seed ui/shots/phone.json --role phone --size $size; done
  git checkout -q -- ui; echo "UI-CLEAN $(git diff --quiet HEAD -- ui && echo yes || echo no)"
}

plant() { echo "=== PLANT $1"; $PY proof/plant.py "$1"; }
undo() { git checkout -q -- ui; if git diff --quiet HEAD -- ui; then echo "=== UNDONE $1 clean"; else echo "=== UNDO-DIRTY $1"; fi; }
plants() {
  plant clear_all && { i3_line p-clear_all 1366x768; probe item3 p-clear_all; }; undo clear_all
  plant shuffle_one && i4_line p-shuffle_one; undo shuffle_one
  plant no_page_keys && { probe item5 p-no_page_keys; i5_keys p-no_page_keys; }; undo no_page_keys
  plant no_covered && { i5_search p-no_covered; i5_devices p-no_covered; }; undo no_covered
  plant press_saved && probe item6 p-press_saved desk phone; undo press_saved
  plant hide_every_name && { i6_phone p-hide_every_name; probe item6 p-hide_every_name phone; }; undo hide_every_name
  plant fresh_on_phone && i7_phone p-fresh_on_phone; undo fresh_on_phone
  plant no_open_search && i7_desk p-no_open_search; undo no_open_search
  plant color_inherit && i8_line p-color_inherit; undo color_inherit
  plant no_notice_room && probe item9 p-no_notice_room; undo no_notice_room
  plant no_notice_height && { i9_line p-no_notice_height 1366x768; i9_line p-no_notice_height 720x540; probe item9 p-no_notice_height; }; undo no_notice_height
  plant no_window_top_fallback && probe item9top p-no_window_top_fallback; undo no_window_top_fallback
  plant bars_give_room && i12_tall p-bars_give_room; undo bars_give_room
  plant small_hero_low && i12_low p-small_hero_low; undo small_hero_low
  plant split_title && i13_line p-split_title; undo split_title
  plant no_starting_style && probe item15 p-no_starting_style; undo no_starting_style
  echo "##### FINAL"; git status --short -- ui; echo "UI-CLEAN $(git diff --quiet HEAD -- ui && echo yes || echo no)"
}

for what in "$@"; do
  case "$what" in
    items) items ;;
    plants) plants ;;
    *) "$what" ;;
  esac
done
echo "##### END"
