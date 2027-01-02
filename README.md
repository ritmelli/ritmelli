# Notes on the saves of the settings

Working notes for the next parts of #3107 and #3171. Nothing here is part of the app, and no PR opens from this branch.

- `copy.patch`: a draft that keeps beside a settings file that is cut, unreadable, newer or replaced while the app is open, as `settings.unopened-1.json` and so on. It was written over `39f0ac6`, a commit of #3182. On the head of that PR only `saves_tries_test.py` and `equivalent.toml` need a hand. Ten mutants of it have no test yet.
- `held.py`: the four cases of #3107 and the cases of the earlier reviews, 20 lines. It exits with 0 when each is right.
- `holds.py`: 45 cases, with the times, the temporary files and #3171. Two differ on `main` and on #3182: a file that the app cannot read is written over.
- `orders.py <first seed> <orders>`: drawn orders of events around saves, with a made-up clock. Each count but `saves` and `failed` should be 0.
- `other_program.py`: the app in `--mock` while a script plays another program that edits the file.
- `plants.py`: one wrong change at a time in the storage code, and the scenarios that fail. Its anchors are those of `64432cc` and need an update.
- `all.sh [base]`: `held.py`, `holds.py`, `orders.py` and the storage tests, on the commit of now and on the base, all at the same time. Run it from the root of a clone, after `uv sync`. It takes less than a minute.
