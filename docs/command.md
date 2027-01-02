# A command PR

For a PR that fills or changes a command, this file is enough. docs/CONTRIBUTING.md is for the other kinds and the review.

## Its files and its kind

Each command of `catalog/<subject>.toml`, with its frozen name, roles and arguments, is already in
`src/ritmelli/features/<subject>/<command>.py`, a shell until a PR fills it: `example=None` in `@command`, no `apply`.
A command PR fills it, with its `apply`, its `example`, its scenarios in `<command>_test.py` and its proof script in
`<command>.proof.toml`. Next to it, `messages.toml` holds the text of each refusal, `on_<event>.py` what happens when
an effect finishes, `ops/<operation>.py` a rule two commands use, and `state.py` the slice. A name, a role, an
argument or a field of a slice changes first in a PR of `Kind: catalog`: `catalog_test.py`, at the root of
`features/`, fails while the code and `catalog/` differ.

The Budget's Plan step fails each file outside its kind but `elevator/caught/`. The root of `features/` is core.

- `command`, a command, new or changed, and its button: `src/ritmelli/features/*/**` and `ui/src/pieces/**`. The
  verifier shows its proof script failing on the base, and attaches a screenshot when there is a button.
- `io-command`, a command whose reply waits for I/O, such as a search: `src/ritmelli/features/*/**`. The verifier
  shows its proof script failing on the base.
- `sound`, a feature that crosses the sound path, such as a new effect in `audio/effects.py` and its executor in
  `audio/mock.py`: `src/ritmelli/audio/**`, `src/ritmelli/features/*/**`, `ui/src/pieces/**` and `typings/**`. The
  verifier runs the short sound measures of the Check, and the proof script of the command.

## Its rules

- At most 3 scenarios per command, counted across all the test files of its folder, and in each test file the limit
  of `limit()` in `tools/lint/scenarios_past_the_file_limit.py`, where the test files of `NOT_COMMANDS` and of `ops/`
  hold more than a test file of a command. A test is a scenario of the command its last `run` sends, and a
  `parametrize` counts its cases. `tools/lint/command_scenarios_across_files.py` counts per command, and its `HELD`
  keeps the commands past 3 at their count.
- A scenario calls `run(start, <Command>(...))` from `ritmelli.testing`, with a slice or a `State` as the start, and
  compares the `Outcome` it returns. The time limit of each test is the `timeout` of `pytest.ini`.
- A refusal is `Outcome(state, rejected=Rejected("<key>", **params))`, and its reply is a 409. Its key is a table of
  the `messages.toml` of the feature, `["<key>"]` with `en = "..."` and `pt = "..."`: `run` fails a scenario whose key
  is not there, and `catalog_test.py` fails with no `pt`. A `{param}` of a text is a param of the `Rejected`: `name`,
  `title` or `given` for a value, `detail`, in `en` only, for an error from outside the app, or a `message()` of the
  key `<key>.<param>.<case>`.
- No comment in Python: the why goes in a name, a test or the PR. The rule is `tools/lint/no_comments.py`.
- Lines copied from another file of `src/`, 80 characters or more past the imports, the decorators, the short lines
  and the test functions, fail `tools/lint/line_copied_between_scripts.py`. Keep one copy, in `ops/`. A copy
  with nothing but signatures passes, in the app and in the tests: a fake repeats the signature of what it replaces.
- The Mutation check changes each changed line of a `.py` that is not a test, one change at a time, and runs the tests
  of its folder and of each folder above it, never below. It prints each change no test caught, as
  `<file>:<line>: <function>: <change>`, and exits with 1. With none, it prints nothing. On your commit:
  `uv run python tools/mutation/mutate.py $(git merge-base origin/main HEAD)`. A change that alters nothing the code
  does goes in an `equivalent.toml` in the folder of the changed file, with the keys of
  `tools/mutation/equivalent.toml`, and the check skips it.

## Its proof script

The Proof step of the Check, `uv run python tools/proof/prove.py`, runs each proof script in an app of its own, in
`--mock`, and prints `PASS <file> step <n>` or `FAIL <file> step <n>: <why>`. Each line of the standard error of
the app that starts with `Traceback (most recent call last)` prints `FAIL <file>: the app logged a traceback`. In
`--mock` a `ref` resolves, but `mock:refuse` fails to resolve and `mock:broken` fails on the deck. `mock:live-stream`,
which the text `v=live-stream` finds, has no end: it plays, and its download runs only for a save, and never ends. A
proof script holds a seed and steps:

```toml
[seed.queue]
items = [{qid = "q1", ref = "mock:refuse", title = "Refused"}, {qid = "q2", ref = "mock:one", title = "One"}]

[[step]]
role = "remote"
command = "skip"
args = {}
reply = {ok = false, status = 409, error = {key = "queue.play_failed"}}

[[step]]
role = "phone"
command = "skip"
args = {}
reply = {ok = true, data = {ref = "mock:one", title = "One"}}
state = {"queue.items" = [], "playback.status" = "playing"}
```

- `[seed.<subject>]` holds fields of that slice at the start. A step takes only `role` (`pc`, `phone`, `public` or
  `remote`), `command`, `args`, `reply` and `state`, or only `restart = true`. `reply` and `state` check only what
  they hold: in a table, the keys the script writes; in a list, its length and each item.
- `restart = true` closes the input of the app, fails unless it exits with 0 within 2 s, and starts it again with no
  seed on the same data folder. A script with it runs the app with `--data` on a new folder, where `storage` writes.
- `reply` checks `ok`, `data` or `error`, and `status`, the HTTP code, which a refusal writes. `state` checks each
  `<subject>.<field>` that `pc` sees within 2 s after the reply. TOML has no null: check a `None` through another field.
  A field its slice marks with `unseen(...)` reaches no page, so no `state` can check it.
- The Proof step also sends the `example` of each filled command as each of its roles but `public`, for a 200 or 409.

## The Check and the PR

On Windows, some tests load DLLs that have to be built first: "Set up and run the Check" of docs/CONTRIBUTING.md
gives the two builds.

On a branch, after the last change, run `uv run python tools/check.py` from the root of the clone. It runs each step of
`.github/workflows/check.yml` that is one `uv` line. When all of them pass and no file changed meanwhile, it writes
`elevator/caught/<branch>.json`, with each `/` of the branch as `-`. Commit that file with the PR: the Caught step of
the Budget check fails when the PR lacks it, or when a file of the PR changed after that run.

The title is `feat(features): <what the command does now>` or `fix(features): <what is true after the fix>`, with
`audio,features` as the scope when `audio/` changes too: lower case after `: `, no period, at most 100 characters.

The body follows `.github/pull_request_template.md`: `Kind: <name>` as its first line; up to 15 lines on what changes
for the person using the app; `## What was cut`, what left and why, when the PR ports or cuts something; `## Proof`,
with what the verifier runs, from its kind above, and last `Pending: run by a verifier who did not write the code.`;
and `## Review`, with a `Round <n>` line for each review round of `review.toml` and `No open findings.`, which the Body
step of the Budget check reads. The verifier, who wrote no commit of the PR, puts the card in place of the `Pending`
line, ending with `Verdict: PASS on <head>`. Until then the Proof step of the Budget check fails.
The workflow `pr` writes this body, runs the review rounds and the proof.
No local path or secret in the body. Citations fails a `path:N` that the head lacks, and one with no
code that the cited line holds: cite `server.py:2136` of `v0.7.0` for `/api/queue/play`, on one line.
