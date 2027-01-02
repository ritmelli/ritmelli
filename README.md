# Notes on the saves of the settings

Working notes for the parts of the request that #3045 started. Nothing here is part of the app, and no PR opens from this branch. The draft of the copy beside the file is gone from here: #3224 has it, written again.

- `held.py`: the four cases of #3107 and the cases of the earlier reviews. It exits with 0 when each is right.
- `holds.py`: 69 cases, with the times, the temporary files, #3171 and the copies. Two differ on `main` and on #3224: `2951-1` and `2971-1`, a file that the app cannot read and that takes the swap.
- `orders.py <first seed> <orders>`: drawn orders of events around saves, with a made-up clock. `notice`, `lost`, `late`, `after`, `torn`, `left`, `gone`, `twice` and `own` should be 0. `raced` and `nolinks` count the known limits of #3224: a change between the last reading and the swap, and a disk with no links.
- `other_program.py`: the app in `--mock` while a script plays another program that edits the file.
- `plants.py`: one wrong change at a time in the storage code, and the scenarios that fail. Its anchors are those of `64432cc` and need an update.
- `all.sh [base]`: all of them but the last two, with the storage tests, on the commit of now and on the base, at the same time. Run it from the root of a clone, after `uv sync`. `ONLY=orders` and `ONLY=rest` share the work between two machines, in about half a minute.
