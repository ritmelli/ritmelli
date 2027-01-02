# Agents

Ritmelli plays music and sound effects through the microphone of a Windows PC, in any game or voice call, and changes the voice live.
The person using it is in the middle of a match or a call, with friends listening.
So the sound does not stop, a muted voice never gets out, and nothing asks for their attention.
A good change is one that person notices because something now works, or does not notice at all.
Between two ways that work, take the one with less to learn.

Before you write anything, say which kind of change it is: one entry of kinds.toml.
The first line of the PR body is `Kind: <name>`.
Every file the PR changes, except its file in `elevator/caught/`, must match one of that kind's paths.
The Budget check enforces this with kinds.toml from the base branch.
The PR title follows "Its title" in docs/CONTRIBUTING.md, or docs/command.md for a command PR, and the Budget check enforces it.
If no kind fits, the change is core: stop and ask the owner. Write `Kind: core` only when the owner asked for the change, and name the request on the next line, as "Core" in docs/CONTRIBUTING.md says.
After the first line, a short summary says what changes for the person using the app; "Its body" in docs/CONTRIBUTING.md has its limits and the only sections under it.

## House rules

- A PR changes at most 400 lines. The paths in .github/uncounted-paths.txt, such as uv.lock, the fixtures and the seven filter sources kept as in v0.7.0, do not count.
- Over 400 lines, even during a fix, the session running the work splits the approved change into smaller PRs without asking the owner again. Keep the requested behavior, tests and dependencies. When one session both writes the code and runs the work, it handles the split itself.
- At most 3 pushes after the PR opens. Past that, close it and start again with a smaller plan; .claude/rules.md says which finding may stay open instead. A push that only merges the base does not count, keeps the proof and needs no review round, also when it resolves a conflict; a change of the merge outside its conflicts counts as a push. The required checks still apply, the merge queue tests the merged code, and the final review sees the resolution.
- A PR is written, reviewed in the rounds of review.toml and proved by the workflow `pr` of .claude/workflows/; docs/process.md has the whole cycle.
- A fix brings the input that failed, as a scenario next to the code.
- A new command or field goes first in catalog/, in a PR of Kind: catalog.
- Tests sit next to the code: at most 3 scenarios per command, 6 per test file elsewhere. A new voice effect or piece brings none, and a source only the tests of its own rules; the catalog conformance covers it. The conformance of a catalog sits in its folder or a folder above it, where the Mutation check finds it. For a file the catalog kind covers outside features/, the Mutation check also runs the tests at the root of features/. The rules are tools/lint/command_scenarios_across_files.py and tools/lint/scenarios_past_the_file_limit.py.
- English everywhere, one name per concept, from GLOSSARY.md. No `utils.py`, `helpers.py`, `common/` or `Manager`. No date, round, PR number or song name in code. The exception is tools/lint/<name>_test.py: it cites the PRs of its occurrences as `#<n>`, and tools/lint/run.py requires it.
- No comment in Python: the why goes in a name, a test, the PR or docs/. The rule is tools/lint/no_comments.py.
- Record each finding with tools/finding.py: the elevator in "Findings" of docs/CONTRIBUTING.md. What a finding in two PRs becomes is the owner's triage: open no PR for it until the owner asks.

## Where things live

```text
Command, or a rule of a command ............ src/ritmelli/features/<subject>/<command>.py
What happens when something finishes ....... src/ritmelli/features/<subject>/on_<event>.py
A rule shared by several commands .......... src/ritmelli/features/<subject>/ops/<operation>.py
The frozen name of a command or a field .... catalog/<subject>.toml
The proof script of a command .............. src/ritmelli/features/<subject>/<command>.proof.toml
A new side effect (file dialog, OS call) ... src/ritmelli/ports/<lib>/effects.py and run.py
Voice effect ............................... src/ritmelli/features/voice/effects/
Music source, YouTube fix .................. src/ritmelli/sources/
Screen piece, text, visual tweak ........... ui/src/pieces/
Where a piece sits on the screen ........... ui/src/layouts/
A tuned number ............................. the tuning.py next to the code that uses it
What is saved to disk ...................... src/ritmelli/storage/
CORE, owner only: kernel/, update/, machine/, storage/legacy/, filter/, installer/, .github/, tools/,
                  .claude/, sources/conformance_test.py, transports/, features/*_test.py, and every file at
                  the root but pyproject.toml and uv.lock
```

## What to read first, after this file

- New command, or a shell to fill: docs/command.md. From the code, the docstring of src/ritmelli/kernel/command.py and not the rest of the file, catalog/<subject>.toml, one neighbour command with its on_<event>.py files and its proof script, the state.py of its feature.
- Rule of a command that exists: docs/command.md. From the code, the docstring of src/ritmelli/kernel/command.py and not the rest of the file, catalog/<subject>.toml, the command, the ops/ it calls and one neighbour command, the state.py of each slice it crosses, the on_<event>.py files of its folder.
- Voice effect: a sibling effect and src/ritmelli/features/voice/effects/README.md.
- Screen piece: the piece and the header of ui/src/mirror.js.
- YouTube fix: the file in src/ritmelli/sources/youtube/ that the error points to.

## Core

Core is the CORE line above, and every path no other kind covers. Only the `core` kind covers it. kernel/ is closed and stays under 900 lines of code, its tests aside: a change needs an issue that shows the command or the reaction it cannot express.
A core PR goes in through the merge queue with every check green, after its proof card and the decision of the final reviewer the owner named. An agent never bypasses a check.

## Final review

For every PR, run `final-review` in the T3 Code project on the clone. If the gate passes, send its `review` object
to a fresh `delegate_task` and wait for the decision. Only GPT‑6.3 Astra through Codex at xhigh effort decides
MERGE or HOLD. If unavailable, report the block and leave the PR open. Repeat the review on a new head.

If this file and the code disagree, the code wins.

## Proof

The proof of a PR is what its kind says in `proof`, run by a verifier that did not write the code. The merge queue takes only PASS.
The proof card sits under `## Proof` in the PR body and ends with `Verdict: PASS on <head>`. The Budget check reads it on the current head: a push after the proof asks for it again, unless that push only merged the base, also when it resolved a conflict.
