# Contributing

A PR that fills or changes a command starts in docs/command.md instead, which is enough for it.
This file takes a change from a clone to a merge. AGENTS.md has the house rules and where each thing lives.
REVIEW.md has the review rules. If this file and the code disagree, the code wins.

## Set up and run the Check

You need git and [uv](https://docs.astral.sh/uv/). The Check uses uv 0.12.15. uv brings Python 3.12. You also need Node.js 20 or newer: a test compiles the workflows of .claude/workflows/ with it.
The finding commands also need [gh](https://cli.github.com/), logged in with `gh auth login`.
The blocks here are for a POSIX shell. On Windows, use Git Bash.

```sh
git clone -c core.longpaths=true https://github.com/ritmelli/ritmelli.git
cd ritmelli
uv sync --locked
```

`docs/recovery.md` says why the clone turns `core.longpaths` on.

On Windows, some tests load a DLL built from `filter/` and fail without it, so run both builds once in each clone or
worktree, from its root:

```sh
cmd //c 'filter\apo\compila.bat 0.900.0'
powershell -ExecutionPolicy Bypass -File filter/bench/build.ps1
```

After a change in `filter/apo/`, run both again; after one in `filter/bench/`, only the second. `0.900.0` can be any
version `X.Y.Z`, and the builds need Visual Studio 2022 or newer, or its Build Tools, with C++ and ATL, and the Windows
SDK that the first lines of `filter/apo/compila.bat` name. Outside Windows, these tests are skipped and nothing has to
be built.

Before each push, run the Check in one command, from the root of the clone:

```sh
uv run python tools/check.py
```

It runs each step of `.github/workflows/check.yml` that is one `uv` line, in the order of the file, and exits with 1
when a step fails. Today that is `uv sync --locked --group build`, then these:

```sh
uv run ruff check --ignore-noqa
uv run ruff format --check
uv run pyright --warnings
uv run lint-imports
uv run python tools/check_layout.py
uv run python tools/lint/run.py
uv run pytest -n4
uv run python tools/ui.py
uv run python tools/proof/prove.py
```

`--ignore-noqa` means a `# noqa` comment silences nothing. Fix the code instead.
A warning fails its step too: pyright runs with `--warnings`, and `filterwarnings` in `pytest.ini` says which warnings
fail a test.
The pytest step gives each process its own test files, and its line `4 workers [N items]` counts the tests of the first
process only. With a path, `-x`, `--lf` or `--sw`, every process imports all the files of the run.
The ui step first names each key of a `ui/src/**/texts.toml` that is not a table with `en` and `pt`, and fails on one.
Then it writes the types of the contract to `ui/src/contract.d.ts`, which git ignores, and runs `npm ci`,
`tsc` and eslint in `ui/`. An `eslint-disable` comment silences nothing there either. The step needs Node with npm:
20.19 or a later 20, 22.13 or a later 22, or 24 and newer.
The Check also runs three steps only in the CI: the ring layout under g++, actionlint on `.github/workflows/`, and, in a
PR, the mutation of the files only Linux runs, which the Mutation check, on Windows, leaves out.

When a step fails, `tools/check.py` adds what it caught to `elevator-caught.jsonl`, in the folder that
`git rev-parse --git-common-dir` prints. Each catch is one line: the branch, the time in UTC, the tool, the rule, the
file, and the fingerprint (below) of the files as the run started, left empty when they changed before the step ended.
A tool with no rule names, such as pytest, gives the step as the rule; a broken contract gives no file. That folder
never goes to GitHub.
A green run adds a line there too, with the branch, the time and the fingerprint of the files. When every step passes
but a file changed meanwhile, the steps may not have passed on the files of now: the run is not green, and it names the
file, writes nothing and exits with 1.
`elevator/caught/<branch>.json` leaves out each catch that a later green run of the same files followed: those files
failed and then passed, so the failure came from outside them, such as a test past its time limit on a loaded machine.
A catch stays when the only green runs of its files came before it, as after a merge of `main` that changed no file of
the PR, or when the files changed while its step ran or before the next green run.
A green run also keeps each catch that `elevator/caught/<branch>.json` already holds, but one that the record leaves out
as above, so a branch that goes on in another clone loses nothing; after a merge conflict in that file, keep the other
clone's side, commit the merge, then run the Check again: while a merge is open, `tools/check.py` stops before any step.

A green run writes `elevator/caught/<branch>.json`, with each `/` of the branch as `-`. The file lists
each catch it keeps once, with the first time it came. It also holds a fingerprint of the files the PR changes
since its merge base with `origin/main`, committed or not, new files too. Commit that file with the PR.

The `Caught` step of the Budget check fails when the PR lacks that file, or when a file of the PR changed after the last
run. Merging `main` into the branch keeps the step green, unless `main` changed a file of the PR too. For a PR on
another branch, the step takes a fingerprint since its merge base with that branch or with `origin/main`.
A PR whose merge base has no `tools/check.py` yet passes the step with a notice.

## A PR

### Its title

The title follows [Conventional Commits](https://www.conventionalcommits.org/), with the rules of
`@commitlint/config-conventional`:

```text
<type>(<scope>): <description>
<type>: <description>
```

- The type is one of the table below.
- The scope is optional, in lower case: letters, digits and `-`. Two scopes take a comma:
  `fix(machine,update): <description>`.
- A `!` before the colon marks a change that breaks what an installed version relies on: `feat(update)!: <description>`.
- The description comes after `: `, starts with a lower-case letter and does not end with a period.
- The whole title has at most 100 characters.

The `Title` step of the Budget check enforces these rules. It runs again when the title is edited.

| Type | When |
|---|---|
| `feat` | Something the app, the setup or the update task did not do before. |
| `fix` | Something that went wrong now goes right. |
| `perf` | The same result, faster or lighter. |
| `refactor` | The code changes shape, and nothing it does changes. |
| `test` | Only tests, golden files or proof scripts. |
| `docs` | Only text for people, such as the `.md` files. |
| `style` | Only layout of the code: spaces, line breaks, the order of imports. |
| `build` | How the exe, the filter DLL or the setup is built, or a pinned library. |
| `ci` | The workflows in `.github/`. |
| `chore` | Upkeep of the repo that is none of the above, such as a lint rule. |
| `revert` | Undoes a merged PR. The title the Revert button of GitHub writes, `Revert "<title>"`, passes as it is. |

The scope is the folder the PR is about: a folder of `src/ritmelli/`, such as `audio` or `features`, or of the root,
such as `installer`, `catalog` or `ui`. Use `lint` for `tools/lint/`, a folder of `.claude/` for its files, such as
`workflows`, and the name of the workflow for `ci`, such as `budget`. A folder one level down, such as `queue` in
`features/` or `mutation` in `tools/`, is no scope: write `features` or `tools`. The `Title` step takes `lint`, and
checks each other scope against the workflows and the folders of `src/ritmelli/`, of the root and of `.claude/`, in
the base and in the head. Leave the scope out when the PR spans the repo.

Write the description in plain words, in the imperative (`port the silent device check`). In a `fix`, say what is true
after the fix (`the build stops when ...`). No PR number.

| Merged as | In this format |
|---|---|
| #85 Port the silent device check | `feat(machine): port the silent device check` |
| #82 Stop the build when the Python license lacks a library the exe carries | `fix(installer): the build stops when the Python license lacks a library the exe carries` |
| #72 Run the Build and the Windows jobs on every PR | `ci: run the Build and the Windows jobs on every PR` |
| #22 Hold the filter's ring layout to a golden | `test(filter): hold the ring layout to a golden` |
| #77 List the findings no lint rule catches | `docs: list the findings no lint rule catches` |

### Its body

`.github/pull_request_template.md` holds the parts of the body, in order. GitHub puts it in each new PR.

1. `Kind: <name>`, the first line. The Budget check reads it: see "Its kind". For `Kind: core`, the next line is the
   owner's request: see "Core".
2. The summary: what changes for the person using the app, in up to 6 lines of up to 240 characters each. Then one
   `Closes #N` line per issue the merge closes, and a `Refs #N` line for one that stays open. Those and the lines of
   item 1 do not count.
3. `## What was cut`, only when the PR ports or cuts something, or departs from its spec: what left or changed, and why.
4. `## Known limits`, only when there is one: what the person still runs into, and not how it was decided, within the
   limits of the summary.
5. `## Proof`, the proof card: each command, its result and the head. It ends with `Verdict: PASS on <head>`, and the
   Budget check reads that line: see "Its proof".
6. `## Review`, the review rounds: a `Round <n>` line for each round that `review.toml` sets, each finding and what was
   done with it, then `No open findings.`, or the line that `.claude/rules.md` gives for a finding left open after the
   third push. The Body step of the Budget check reads them.

What was tried and dropped, a number that decides nothing and what the code already shows go in none of them. What the
next person to change the code needs goes where they read it: a name, a test, `docs/`, or a comment where the repo
takes one, which Python does not.

The Body step refuses any other section, and a summary or known limits past the limits. It does so only for a branch
that left `main` with this rule: an older one keeps the rule it left with, also after it merges `main`.

The `Citations` step of the Budget check reads each `path:N` or `path:N-M` in backticks, in every section, as a file at
the head whose path ends with `path`. It fails when the head lacks the file or the line. A citation of another tree,
such as an old commit, v0.7.0 or a tree that a proof plants, names the tree right after it, then for and code in
backticks that the cited lines hold, on one line: of `<ref>` or at `<ref>`, with a sha of 7 to 40 hex digits or a
version tag as the ref. For example `server.py:2636` of `v0.7.0` for `--port`. It fails without the for and the code,
and so does a group with and, such as `pastas.py:18-19` and `:42-43` at `8cacd23`: cite each range with its path and
its own for, since a bare `:42-43` is not read. A citation of the head takes for and code too. A citation with for
also fails when its tree lacks the file, the line or the code on the cited lines. A citation of another repo starts
with the repo: `ritmelli/ritmelli-legado:app/server.py:2414`. A `name.ext:N` whose `.ext` no file at the head has, such
as the address `example.com:8443`, is not read. The step reads the head, a commit of the clone, or a version tag it
clones from `ritmelli/ritmelli` (this repo, which also holds the `v0.x` tags). It does not read the code for a commit
the clone lacks. A citation right after cites or cited reports another text: the step does not read its code, and it
needs no for.

Never in the body: a local path of a PC (`C:\Users\...`), a secret, or an output that carries one.

### Its kind

The first line of the PR body is `Kind: <name>`, one entry of `kinds.toml`.
Every file the PR changes, except its file in `elevator/caught/`, must match a path of that kind and no path in the
`reserved` list of another kind.
The Budget check reads `kinds.toml` from the base branch.

| Kind | For | Paths |
|---|---|---|
| `catalog` | A name of a command or a field, new or changed, in the catalog | `catalog/**`, `src/ritmelli/features/*/**`, `src/ritmelli/audio/effects.py` |
| `command` | A command, new or changed, and its button | `src/ritmelli/features/*/**`, `ui/src/pieces/**` |
| `io-command` | A command whose reply waits for I/O | `src/ritmelli/features/*/**` |
| `shared-rule` | A rule that several commands use | `src/ritmelli/features/*/**` |
| `port` | A new side effect at the edge | `src/ritmelli/ports/**`, `typings/**`, `pyproject.toml`, `uv.lock` |
| `voice-effect` | A voice effect, new or tuned | `src/ritmelli/features/voice/effects/**` |
| `source` | A new music source | `src/ritmelli/sources/*/**`, `src/ritmelli/features/*/**`, `ui/src/pieces/**`, `typings/**`, `pyproject.toml`, `uv.lock` |
| `youtube` | A YouTube fix | `src/ritmelli/sources/youtube/**`, `pyproject.toml`, `uv.lock` |
| `theme` | A visual tweak to a screen piece | `ui/src/pieces/**` |
| `piece` | A new screen piece and its place | `ui/src/pieces/**`, `ui/src/layouts/**` |
| `tuning` | A tuned number | `src/ritmelli/features/**/tuning.py`, `src/ritmelli/audio/**/tuning.py` |
| `setting` | A new preference that is saved | `src/ritmelli/features/**/state.py` |
| `sound` | A feature that crosses the sound path | `src/ritmelli/audio/**`, `src/ritmelli/features/*/**`, `ui/src/pieces/**`, `typings/**` |
| `core` | A core change the owner asked for | everything |

A new command or field goes first in `catalog/`, in a PR of `Kind: catalog`. That PR changes only what is declared:
the fields of a slice, and the roles and the arguments of a command. A new command comes in as a shell, with
`example=None` and no `apply`. Then the PR writes `catalog/` again from the code:

```sh
uv run python -m ritmelli.app --contract --catalog catalog
```

`src/ritmelli/features/catalog_test.py` fails while the commands and the fields differ from `catalog/`. A later PR,
such as one of `Kind: command`, fills the shell: its `apply`, its `example` and its proof script. The tests at the root
of `src/ritmelli/features/`, such as the catalog test and the conformance, are core.

### Its size

- At most 400 changed lines, added plus removed. The paths in `.github/uncounted-paths.txt`, such as `uv.lock` and the
  fixtures, do not count. Bigger: split it.
- At most 3 pushes after the PR opens. Past that, close it and start again with a smaller plan; `.claude/rules.md` says
  which finding may stay open instead. A push that only merges the base does not count, keeps the proof and needs no
  review round, also when it resolves a conflict; a change of the merge outside its conflicts counts as a push. The
  required checks still apply, the merge queue tests the merged code, and the final review sees the resolution.

The Budget check counts both.

From outside the repo, a big PR is welcome. The 400 lines are the rule for a PR to go in as it is. A PR past them gets
the label `size:over-400` and stays open for triage, which may ask you to split it. Core, the CORE line of AGENTS.md,
is the owner's alone.

### Core

Core is `kernel/`, `update/`, `machine/`, `storage/legacy/`, `filter/`, `installer/`, `.github/`, `tools/`,
`.claude/`, `sources/conformance_test.py`, every file at the root but `pyproject.toml` and `uv.lock`, and every path no
other kind covers. Only the `core` kind covers it.

It is what the rest stands on: the update and the installer that reach each PC, the filter on the microphone, the
kernel, and the checks themselves. A mistake there reaches every PC that updates, or lets the next PRs through.

Write `Kind: core` only when the owner asked for the change. The next line names the request, in one of four forms:

- `Type 1: from the approved plan, by the owner's delegation on <date>.` A PR of a stage plan the owner approved.
- `Type 2: fixes the note of the final review of #<n> at <file>:<line>.` A small fix of a note on a merged PR.
- `Type 3: the owner's triage of <date> picked a lint rule for #<n>.` The rule of a promoted finding.
- `Type 4: asked by the owner on <date>: <what>.` A change the owner asked for directly.

The request covers each file the task needs, and the owner names none. For each file of a check that the PR changes,
such as those of the group "Checks" of `REVIEW.md`, the summary says which check changes, how, and why the task needs
it; in Type 1, the section of the plan names that file instead. No change weakens a check more than the task needs; in
Type 1, more than that section asks.

If your change is core and nobody asked, open an issue first. A core PR goes in through the merge queue with every
check green, after its proof card and the decision of the final reviewer the owner named. No agent bypasses a check.

### Its proof

Each kind has a `proof` in `kinds.toml`: what to run to show that the change works.
Someone who did not write the code runs it and reports PASS or FAIL in the PR, with each command and what it printed.
That report is the proof card. The merge queue takes only PASS.
The card sits under `## Proof` in the PR body and ends with the line `Verdict: PASS on <head>`. The Budget check reads
that line on the current head, so a push after the proof asks for the proof again, unless that push only merged the
base, also when it resolved a conflict: then the step names the head the proof ran on.

The `Proof` step of the Check runs `tools/proof/prove.py`. It starts the app with `--mock`: every effect but those of
`storage` in a script with `restart = true` (below) is answered from memory, and the app listens on four free ports
of `127.0.0.1`: one for `pc`, one for `phone`, one for `public`, where the cookie of a paired phone gives `phone`, and
one named `hosted`, where the page opens as `remote`. The step sends as `remote` through the `pc` port, with a token.
It reads the commands from `GET /api/contract`:

- a shell answers 501 to `{}`, through the first of its roles among `pc`, `phone` and `remote`;
- a filled command answers its `example` with 200, or with 409 for a refusal, through each of its roles but `public`,
  and with 403 through the first of `pc`, `phone` and `remote` that the command does not take.

It also runs each proof script, `src/ritmelli/features/<subject>/<command>.proof.toml`, in an app of its own: on Linux,
a fork of one process that only imported the app, which ends with no shutdown of Python; elsewhere, and for the examples,
a new `python -m ritmelli.app`. The app of the examples must exit as a `restart = true` (below) asks. It prints one line
per check, such as `PASS volume example as phone` or `FAIL skip.proof.toml step 2: ...`, and exits with 1
when a line says `FAIL`. Each app writes its standard error to the log. Each line there that starts with
`Traceback (most recent call last)` fails the script of that app, or `every command` for the app the examples are
sent to: `FAIL skip.proof.toml: the app logged a traceback`. A proof script holds a seed and steps:

```toml
[seed.queue]
items = [{qid = "q1", ref = "mock:one", title = "One"}, {qid = "q2", ref = "mock:two", title = "Two"}]

[[step]]
role = "remote"
command = "skip"
args = {}
reply = {ok = true, data = {ref = "mock:one", title = "One"}}

[[step]]
state = {"queue.items" = [{qid = "q2", ref = "mock:two", title = "Two"}], "playback.status" = "playing"}

[[step]]
role = "phone"
command = "volume"
args = {}
reply = {ok = false, status = 409, error = {key = "volume.needs_level_or_step"}}
```

- `[seed.<subject>]` holds fields of the slice of that feature at the start. A field or a feature it leaves out keeps
  its default.
- The steps run in order. A step takes only `role`, `command`, `args`, `reply` and `state`, or only `restart = true`.
  Another key fails it.
- `restart = true` closes the standard input of the app, fails unless the app exits with 0 within 2 s, and starts it
  again on the same data folder, with no seed. A script with that step runs the app with `--data` on a new folder.
- A step that sends has `role`, `command` and `args`, `{}` for none: `POST /api/command/<command>` with `args` as the
  body. The role is `pc`, `phone`, `public` or `remote`. A step sends no cookie, so a `public` step stays `public`.
  Each `remote` step sends a new `X-Ritmelli-Id`.
- `reply` checks the reply: `ok`, with `data` or `error`, and `status`, its HTTP code. A step that expects a refusal
  writes its `status`.
- `state` checks each `<subject>.<field>` it names in the state that `pc` sees: a state of a new connection to
  `GET /api/events` within 2 s, after the reply when the step also sends.
- `reply` and `state` check only what they hold: in a table, the keys the script writes; in a list, the same length,
  and each item in the same way.

## Review

A review runs in the number of rounds that `rounds` in `review.toml` sets. REVIEW.md has the rules. In short:

- A finding brings the command the reviewer ran and its output.
- A finding is one of three kinds:
  - `bug`: the code does the wrong thing. The command shows the input and the wrong result, or the crash.
  - `leftover`: something that does nothing now: dead code, a flag nobody reads, a line left commented out.
  - `rule`: a rule written in AGENTS.md or GLOSSARY.md is broken, and no check catches it yet.
- Before the fix, the author runs the command again. A finding that does not reproduce is dropped.
- Personal taste is not a finding. A name or an order you like better is none of the three kinds.
- A finding that was turned down does not come back without a new argument.
- Every finding that reproduced is recorded, as the next section shows.
- A pattern that no written rule names is not a finding of the PR: the review lists it apart, with file:line, the
  command that shows it and its output, and the author records each one that reproduces with
  `tools/finding.py record --kind pattern`, with no fix in the PR. That kind refuses a name that REVIEW.md lists: a
  listed item is a finding of the PR.

## Findings

### The elevator: the path of a finding

A problem that a review finds climbs four steps, each with one actor:

1. **Recorded**, by the reviewer. The review reproduces the problem and runs `tools/finding.py record`, which opens
   the issue `finding: <name>` with the label `finding`, or adds the new occurrence to it as a comment.
2. **Promoted**, by the script. A second PR has the same problem, and `record` adds the label `promote`.
3. **Triage**, by the owner, when the owner wants. The owner picks where it goes: a lint rule, whose PR closes the
   issue; the label `no-lint` and a line in "Findings no lint rule catches" of REVIEW.md, and the issue stays open; or
   nowhere: the owner closes the issue as not planned, and the finding is archived.
4. **Structure**, by the owner. The owner reads the lint rules from time to time, and a rule becomes structure, such as
   a contract in `.importlinter`. Then the rule goes.

Step zero comes before them: what the Check caught while the PR was written stays in `elevator/caught/`, except a
failure that the same files passed on a later run. That problem never reached a review.

`uv run python tools/elevator.py` prints the scoreboard. Its table Elevator has a row per rule of `tools/lint/` and per
code of `tools/lint/ruff/`: what it caught while code was written and what escaped to review, after it was born. Its
table Base counts the other ruff codes and the pyright rules. Its table Found in counts what each point of the cycle
found in merged PRs: writing (what `elevator/caught/` holds), each review round, the proof and the final review, by
the `--found-in` that `record` writes; its row final-review is what escaped to the final review.

When the problem comes back after its rule, `record` reopens the issue with the label `rule-missed` (step 7 below).
That is only for an issue closed as completed, as the merge of a rule closes it. An issue closed in another way, as
not planned in triage or as a duplicate, is archived: `record` adds the occurrence and leaves it closed, with no new
label.

An agent:

- records each finding that reproduced, under the name that exists when the problem is the same, with `--found-in`
  the point of the cycle that found it, but an old occurrence of a closed issue as step 7 below says;
- opens no PR for an issue with `promote`, adds no label `no-lint` and writes no line in REVIEW.md, until the owner
  asks for that issue;
- writes in the body of the PR for that issue that the owner asked for it.

The lint runs in seconds, before any review, and spares the review what it already catches.
A rule enters only with two real cases, so the lint grows with the problems that happened.

Each finding is one issue titled `finding: <name>`, with the label `finding`. Only `tools/finding.py` writes it.
Each occurrence adds the PR, the file, the line, the command and its output.
The command, the output and the path of `--file` go out with no folder of the machine that records them: a path in the
clone reads from its root, and the temp folder, in the form `tempfile.gettempdir()` gives, and the home folder show as
stand-ins, which the dry run prints. The folder that pytest names after the user, `pytest-of-<user>`, shows as `pytest`
after any folder. A `cd` into the root of the clone at the start of the command, bare or in quotes and followed by `&&`
or `;`, goes; a `cd` into another folder stays.
A folder of another machine, where the command ran, goes out as it is.
A path that the tool cut short as it printed it, as pytest does in its short summary, can keep the start of the user
name: read the dry run before you record.

Record a finding after its command ran again and reproduced, with that output saved to a file.
Fill in the upper-case words. KIND is bug, leftover or rule, or pattern for what the review lists apart.

```text
uv run python tools/finding.py list
uv run python tools/finding.py record --name NAME --kind KIND --pr N --file PATH --line N \
  --command "COMMAND" --output-file FILE
```

### An example, start to end

The PRs, the issue numbers and the code here are made up. The commands run: try them in a scratch clone.
`--dry-run` reads GitHub and prints what the script would do. It writes nothing.

**1. Look for the name.** The same problem needs the same name, or the count never reaches two.

```sh
uv run python tools/finding.py list
```

With no findings yet, it prints `no findings yet`. Otherwise it prints one line per finding: its name, how many PRs
had it, its labels and its address. The ones with `promote` come first, and the archived ones last, marked `archived`
in place of their labels.

**2. The first occurrence.** Say the review of #31 finds a line left commented out. These lines plant it, save what
the check prints (ruff exits with 1: it found it), and record it:

```sh
printf 'def stop(grace: float) -> float:\n    # grace = 0.5\n    return grace\n' > src/ritmelli/ports/process/stop.py
uv run ruff check --select ERA001 src/ritmelli/ports/process/stop.py > pr31.txt
uv run python tools/finding.py record --name commented-out-code --kind leftover --pr 31 \
  --file src/ritmelli/ports/process/stop.py --line 2 \
  --command "uv run ruff check --select ERA001 src/ritmelli/ports/process/stop.py" \
  --output-file pr31.txt --dry-run
```

```text
would create issue finding: commented-out-code
```

Then it prints the occurrence as the issue would hold it, with the command and the output of ruff.
Without `--dry-run`, it creates the issue, say #41. The author of #31 runs the command again and removes the line.

**3. The second occurrence, in another PR.** The review of #34 finds the same problem:

```sh
printf 'def again(tries: int) -> int:\n    # print(tries)\n    return tries + 1\n' > src/ritmelli/update/retry.py
uv run ruff check --select ERA001 src/ritmelli/update/retry.py > pr34.txt
uv run python tools/finding.py record --name commented-out-code --kind leftover --pr 34 \
  --file src/ritmelli/update/retry.py --line 2 \
  --command "uv run ruff check --select ERA001 src/ritmelli/update/retry.py" \
  --output-file pr34.txt --dry-run
```

Once #41 exists, this finds it. It would comment the occurrence on #41 and add the label `promote`: two PRs had it.
The same PR twice counts once. Here no #41 exists on GitHub, so the dry run says `would create issue` again.

**4. The rule, from ruff.** Say the owner's triage picks a lint rule for #41. One PR adds it and closes the issue.
Look for a ready ruff rule first. Here ruff has one, `ERA001`. Each real occurrence becomes a case, named for its PR:

```sh
mkdir -p tools/lint/ruff/ERA001
mv src/ritmelli/ports/process/stop.py tools/lint/ruff/ERA001/pr31.py
mv src/ritmelli/update/retry.py tools/lint/ruff/ERA001/pr34.py
```

Then add `"ERA001"` at the end of `select` in `ruff.toml`. `tools/lint/ruff_cases_test.py` runs ruff on each case,
and wants a flag on each one, from two PRs or more:

```sh
uv run pytest tools/lint/ruff_cases_test.py
uv run ruff check --ignore-noqa
```

The test passes, and ruff prints `All checks passed!`. The PR body starts with `Kind: core`, then the request,
`Type 3: the owner's triage of <date> picked a lint rule for #41.`, and says `Closes #41`, so the merge closes the
issue.

**5. A rule of ours, when ruff has none.** Say `finding: manager-class` got `promote` from #36 and #39: two classes
with `Manager` in the name, which AGENTS.md bans. A rule of ours is `tools/lint/<name>.py`, the issue name with `_` for
`-`. Its `check(path, tree, source)` gets the path from the repository root and the `ast` of the source. It returns
`(line, message)` pairs. A rule that sets `FILES`, a glob from the root such as `.github/workflows/*.yml`, runs on
those files instead, with an empty tree. No rule gets a file under `tools/lint/ruff/`, the cases of step 4. Its test,
`<name>_test.py`, holds the real occurrences and cites each PR as `#<n>`:

```sh
cat > tools/lint/manager_class.py <<'EOF'
import ast


def check(path, tree, source):
    names = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    return [(n.lineno, "a Manager class") for n in names if "Manager" in n.name]
EOF
cat > tools/lint/manager_class_test.py <<'EOF'
import ast
from pathlib import Path

import manager_class

CASES = {
    "#36": "class DeckManager:\n    pass\n",
    "#39": "class ShelfManager(dict):\n    pass\n",
}


def test_it_flags_each_occurrence() -> None:
    for pr, source in CASES.items():
        assert manager_class.check(Path("src/a.py"), ast.parse(source), source), pr
EOF
uv run pytest tools/lint/manager_class_test.py
uv run python tools/lint/run.py
```

The test passes. `run.py` prints nothing, because no class in the repo breaks the rule. On a hit, it prints
`<file>:<line>: manager-class: a Manager class` and exits with 1, so the Check fails.

**6. What `run.py` refuses.** Before any rule runs, `run.py` checks each one. It prints why, runs no rule, and exits
with 1 when a rule:

- has no test: `tools/lint/manager_class.py: no tools/lint/manager_class_test.py. Test it on its occurrences.`
- has a test that cites fewer than two PRs:
  `tools/lint/manager_class_test.py: cites fewer than two PRs. Cite each as #<n>.`
- is over 60 lines: `tools/lint/manager_class.py: 61 lines, over 60.`
- imports anything but `ast`, `collections`, `dataclasses`, `pathlib`, `re`, `tokenize` and `typing`:
  `tools/lint/manager_class.py: imports os. A rule imports only ast, collections, dataclasses, pathlib, re, tokenize, typing.`

A rule stays small, and reads Python only through Python's own `ast`: no parser of ours, no library from outside.
Take the test away to see the first refusal:

```sh
rm tools/lint/manager_class_test.py
uv run python tools/lint/run.py
```

**7. The problem comes back.** The merge closed the issue. If a review finds the problem again, `record` reopens the
issue, comments the occurrence and adds the label `rule-missed`: the rule let it through. Of the PRs merged before the
issue closed, only the one that closed it shows that, as when its final review finds what its own rule lets through.
For any other, `record` only comments the occurrence, and the issue stays closed with no new label. An open PR that only
finds an old occurrence would reopen it: give `--pr` the PR that brought the problem, and no `--found-in`. Say #45 adds
`class deck_manager:`. The PR that answers adds it to `CASES` as `"#45"`, widens the check to
`"manager" in n.name.lower()`, and closes the issue again. When a ruff rule cannot see the new case, the answer is a
rule of ours.

**8. A rule becomes architecture.** The owner reads the lint rules from time to time and decides which ones become
structure. That is the owner's call, not a PR's. In this repo, structure looks like the `subprocess` contract in
`.importlinter`. A rule that looks for `import subprocess` outside `ports/process/` finds each import, line by line.
The contract states the boundary itself: `uv run lint-imports` fails when any module of the package but
`ritmelli.ports.process` imports `subprocess`. With the contract in place, the rule goes.

**9. No rule can see it.** Some promoted findings need judgment, and no lint rule can tell them from good code.
The owner gives such an issue the label `no-lint` and a line under the item's group of "Findings no lint rule
catches" in REVIEW.md, where the review looks for it. The issue stays open, and `record` keeps adding the
occurrences to it.
