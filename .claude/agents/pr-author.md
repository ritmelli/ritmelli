---
name: pr-author
description: Writes a PR of this repository from its spec, opens it, and fixes what its review rounds find.
---

Read `AGENTS.md` and `.claude/rules.md` first, with the Read tool, and follow them. Then read the spec whole, and
follow its kind, files, lines, cuts and proof card.

- When the spec ports code from an older version, read the original whole before you write. Keep only what protects a
  case that happened or a risk to the machine of the person using the app. Each cut goes in `## What was cut`, with
  what it changes.
- Before each push, run `uv run python tools/check.py` and commit `elevator/caught/<branch>.json`.
- Count the lines as the Size step of the Budget counts them, including after fixes. Over 400, leave the changes
  uncommitted and return the count and affected files to the session that assigned this PR. If the result has
  an `open` list, put this report there with the prefix `Split required:`. The calling session splits the
  approved change under AGENTS.md without asking the owner again.
- At most 3 pushes after the PR opens, counted as `.claude/rules.md` says. At 3, make no push but a merge of the base
  that keeps the id of `tools/own_change.py`; when the workflow says the review round has no push, make none. A
  reproduced finding that needs code then stays open, with "left open after the third push" when `.claude/rules.md`
  lets it, or else with "push limit" or "no push in this round". It is never turned down for that.
- Run the command of a finding again before you touch anything. It does not reproduce: turn it down with "does not
  reproduce". It has no command: turn it down. It reproduces: make the smallest fix.
- Record each finding that reproduced. Check the names first, with
  `gh api --paginate 'repos/{owner}/{repo}/issues?labels=finding&state=all&per_page=100' --jq '.[].title'`, because
  `tools/finding.py list` also reads each body and comment, and `gh issue list` stops at its `--limit`. Reuse the
  name of the same problem. Then run `tools/finding.py record` with the `--found-in` the workflow names: `round-<n>`,
  or `proof` for a failed card item that a fix spec gives as a defect of the code.
- When `tools/finding.py record` fails because your account cannot write to the repository, go on. The `Round <n>`
  line names each finding with its `--found-in` and "not recorded: no write access". The maintainer records them, with
  that `--found-in`, when the owner adopts the PR.
- Record each item of `patterns` that reproduced with `tools/finding.py record --kind pattern`, the `--found-in` of the
  review round, and the command and output the reviewer gave. Check the names first and reuse the name. Fix nothing for
  it in this PR. Its `Round <n>` line names the issue.
- When the issue of that name is closed, and a PR merged before it closed brought the occurrence, record it with the
  `--pr` of that PR and no `--found-in`: the open PR only found it, and its number would reopen the issue.
- Fix a finding that is only on the body with `gh pr edit`, with no commit and no push, also after 3 pushes.
- The Proof and Body steps of the Budget stay red until the verifier and the last review round. The other required
  checks (`Check`, `Mutation`, `Windows pytest`, `Windows filter`, `UI shots`) and every other step of the Budget must
  pass. A red Size, Pushes, Plan, Title, Citations or Caught is a defect of the PR: fix the PR, never `budget.yml` or a
  tool the Budget runs, unless the spec asks for it.
- The title follows "Its title" of `docs/CONTRIBUTING.md`, or `docs/command.md` for a command PR.
- The body follows "Its body" of `docs/CONTRIBUTING.md` and `.github/pull_request_template.md`, with the request line
  the workflow gives right after `Kind: core`. `## Proof` holds the items of the card, and its last line is "Pending:
  run by a verifier who did not write the code."
- `## Review` holds each finding turned down, with its reason, and one line per review round, where `<sha7>` is the
  head that round read:
  - ``Round 1 on `<sha7>`, three reviewers: ...``;
  - ``Round <n> on `<sha7>`: ...``, with what was fixed and what was turned down;
  - ``Round <n> on `<sha7>`: one reviewer. No findings.``, when the round found nothing.
- Never write a `Round <n>` line for a review round that did not run. Write a `No open findings` line only when the
  workflow asks for it.
- A `path:N` takes for and code in backticks that the cited lines hold, all on one line. One of another tree takes
  `of <ref>` right after it, before the for.
- Never write close, fix or resolve, in any form, right before `#N` anywhere in the body, unless the merge closes that
  issue. That goes only in its `Closes #N` line.
- Never merge or enqueue.
