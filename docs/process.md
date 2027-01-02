# The development process

This file is the whole cycle of a change, from the request to `main`: who does what, a stage and its plan, a PR and
its review rounds, where each loop stops, which models run each step, and what the checks force. The workflows of
`.claude/workflows/` run the steps. `AGENTS.md` has the house rules, `REVIEW.md` the review rules, and
`docs/CONTRIBUTING.md` the title, the body and the Check.

## Who does what

- **Contributor**: anyone with a clone. Writes a PR and runs its workflows. An account that cannot write to the
  repository can still run them, as "A PR" below says for its findings.
- **Maintainer**: an account that writes to the repository. Records findings, runs `final-review`, and records the
  findings of a PR the owner adopts.
- **Owner**: asks for each core change, with the request line that "Core" in `docs/CONTRIBUTING.md` gives (Type 1 to
  Type 4). Only the owner approves a plan, does the triage of the findings, and merges a PR the owner holds: with
  `enqueue` false, the final reviewer decides and the owner sends the PR to the merge queue.

## What you need

`docs/recovery.md` says what to install, what to configure and how to resume on a new machine. Two facts of a new
clone:

- Claude Code uses the permissions of `.claude/settings.json` only after its trust dialog, accepted once in an
  interactive session in the clone.
- Do not count on an agent of a workflow loading `AGENTS.md` by itself. So each agent type of `.claude/agents/` and
  each request of `.claude/workflows/` without a type starts with "read `AGENTS.md` first".

## A stage

### When a change needs a plan

A change needs a plan in four cases:

1. it is several PRs that depend on each other;
2. it changes a contract between parts: an effect or an event that two folders use, the format of a data file, or
   `src/ritmelli/kernel/`;
3. a revert cannot undo it: the installer, the updater, a migration of the data of the people who use the app;
4. it changes the architecture: a new folder, port or mode.

A change that fits in one PR, inside one folder, with no contract changed, needs no plan, a feature or a bug alike:
its spec is an issue. Only the four cases above need a plan; any other change needs none. The checks do not ask for
the plan.

### Where the plan lives

On the machine of the person who develops, while they develop, in a folder of theirs outside the clone:
`tools/check.py` counts each new file of the clone as a file of the PR. The plan goes when the stage is done, and no
repository holds it.

### The steps

1. **Map**, **plan**, **three refuters** and **one fix**: the workflow `stage-plan`. Its arguments: `front`, `title`,
   `scope` and `out` (the folder of the map and the plan, outside the clone), then, when needed, `context`, `sources`,
   `format` (an earlier plan as a model), `faithful_lens`, `language` (default `en`) and `model` (default
   `claude-opus-5-6`). The refuters read with three lenses: the code, the smallest plan, and the faithful one.
2. **The council**: two models of two providers read the plan, and each member gives a score from 0 to 10
   and its findings. It needs T3 Code with both providers set up, and it has no command-line way: the session
   that runs the stage calls it from inside T3 Code, as the `stage` skill, `.claude/skills/stage/SKILL.md`, says.
3. **One fix pass** reproduces each finding of the council in the code and applies what is real. Then one check of
   what only a plan can get wrong: the contracts between parts, the order and the waits, the design no test shows,
   and what has no way back. What the checks or the review rounds of a PR catch is left to them.
4. **The owner's approval**, or the owner's delegation, written at the top of the plan.
5. **The waves**: each PR whose waits are on `main` opens, all at once, as "A PR" below says.

The council runs once per plan, never twice. It has no end: each reading of a large plan finds a new detail. The
council reads a stage plan, never a PR. A PR gets its review rounds, and no other review loop with another model runs
on it: the `sol-loop` of other repositories is not part of this one.

## A PR

1. **Write**: the author writes the PR in one commit, with the Check green, and pushes nothing.
2. **Review round 1**: three reviewers, one per lens: faithful (the PR does what its spec says), smallest (what the
   spec does not ask for) and works (the Check and the real use, run again).
3. **Open**: the author fixes, records the findings, pushes, opens the PR and writes the line of round 1.
4. **The other review rounds**, up to `rounds` in `review.toml`: one reviewer each, on what changed since the round
   before, or on the whole PR when nothing changed.
5. **The verifier**, an agent that wrote no commit of the PR, runs the proof card on the head and writes the verdict.
6. **The final review**: the gate (the author, the required checks, the conflicts, the body with the tools of `main`,
   the merge with `main` run through the Check), then the final reviewer's decision, MERGE or HOLD, and its notes,
   recorded as findings.
7. **The merge queue**, with every check green.

The workflow `pr` runs steps 1 to 5, through `pr-round` for each round after the first and `pr-proof` for the proof.
`final-review` runs the gate of step 6. On success it returns `review`, the request the session sends through
T3 Code as described in "Final review" in AGENTS.md. The reviewer enqueues only with `enqueue` true.
After a HOLD, or when `main` moves past a
proved PR, `pr-fix` sends one fix push, runs one review round with no push and the proof again. When that push only
merges `main`, also when it resolves a conflict, `pr-fix` stops after it: the push keeps the proof and needs no review
round. A change of the merge outside its conflicts makes it a fix push. The required checks still apply, the merge
queue tests the merged code, and the final review sees the resolution. The steps of the session that runs the stage
between them, a resumed stage too, are in the `stage` skill.

A change with no plan: from the clone, make a worktree on a new branch, then open Claude Code in the clone with the
worktree among its folders:

```sh
git fetch origin
git worktree add ../my-change -b my-change origin/main
claude --add-dir ../my-change
```

There, run the workflow `pr` with `id` (a short name), `spec` (a file or `#<issue>`), `dir` (the absolute path of the
worktree, which `git -C ../my-change rev-parse --show-toplevel` prints) and `branch`. A core PR adds `request`, its
Type line. Each agent of a workflow runs every command in `dir`.

An account that cannot write to the repository records no finding: the round line names each one with its
`--found-in` and "not recorded: no write access", and the maintainer records them when the owner adopts the PR.

## When it stops

| Loop | Stop | Source |
|---|---|---|
| Review rounds of a PR | `rounds` in `review.toml`, 3 today | `review.toml`; "Rounds" of `REVIEW.md`; the Body step of the Budget |
| Pushes after the PR opens | 3, not counting a push that only merges the base, also when it resolves a conflict; past that, close the PR and start again with a smaller plan; `.claude/rules.md` says which finding may stay open instead | the Pushes step of `.github/workflows/budget.yml` |
| Size | At most 400 changed lines outside `.github/uncounted-paths.txt`. If writing or fixing a PR exceeds the limit, the author reports the count and files before committing. The session running the work splits the approved change without asking the owner again and runs the PR cycle for each part. | the Size step of `.github/workflows/budget.yml` and `pr` |
| Waiting for the checks | when each required check of the head ended, or when the PR is in conflict; the first read is 5 minutes after the push, then one every 5 minutes. Each job has its own `timeout-minutes`, which counts from the start of the job and not from its time in the queue | `.claude/rules.md`; the `timeout-minutes` of `.github/workflows/*.yml` |
| A fix after a HOLD or a move of `main` | one fix push and one review round with no push, within the 3 pushes; a push that only merges `main`, also when it resolves a conflict, has no round and no new proof, also after the third | `pr-fix` |
| The final review | one decision per head: a head that changes during the review means running it again; the merge queue is watched up to 30 minutes | `final-review`; `.claude/agents/final-reviewer.md` |
| A plan | three refuters and one fix pass | `stage-plan` |
| The council | one round | the `stage` skill |

## Models and providers

| Step | Model | Provider |
|---|---|---|
| Map, plan, refuters and fix (`stage-plan`) | Opus 5.6 (`claude-opus-5-6`), or the model the `model` argument names, at xhigh effort | Anthropic |
| The council | Opus 5.6 (`claude-opus-5-6`) at xhigh effort and GPT Astra (`gpt-6.3-astra`) at high effort | Anthropic and OpenAI, each through its provider in T3 Code (Claude, Codex) |
| The pass after the council | Opus 5.6, at xhigh effort | Anthropic |
| Author, reviewers and verifier (`pr`, `pr-round`, `pr-proof`, `pr-fix`) | Opus 5.6, or the model the `model` argument names, at xhigh effort | Anthropic |
| The gate of `final-review` | Opus 5.6, at xhigh effort | Anthropic |
| The final reviewer | GPT‑6.3 Astra (`gpt-6.3-astra`) at xhigh effort | OpenAI through Codex in T3 Code |

If a required provider is missing, stop and report it without substituting a reviewer.

## What the checks force, and what they do not

The checks see one GitHub account: every agent of the owner opens its PRs and commits with it. So who wrote, who
reviewed and who proved is held by the workflows, each step a separate agent, and by the final reviewer, whose gate
checks the body with the tools of `main`, not those of the PR.

| Step | What forces it |
|---|---|
| The kind, its paths, the size, the pushes, the title | the Plan, Size, Pushes and Title steps of the Budget |
| The request of a core PR | the Body step wants a Type line right after `Kind: core`; the final reviewer checks the spec falls in that type |
| The review rounds | the Body step wants a `Round <n>` line for each round of `review.toml` of the base, and a `No open findings` line: the form, not that a round ran. The final reviewer reads the whole PR |
| The proof by a verifier | the Proof step reads only the last line, `Verdict: PASS on <head>`; who ran it is held by `pr-proof` |
| Running `tools/check.py` | the Caught step checks the file of `elevator/caught/` and its fingerprint, which can be computed without the Check |
| Recording the findings | nothing; the workflows record them |
| Walking `REVIEW.md` | nothing; each reviewer returns its walk |
| The sections of the body, the size of its summary and of `## Known limits` | the Body step, for a branch that left `main` with the limits of "Its body" in `docs/CONTRIBUTING.md` |
| `## What was cut` | nothing |
| No local path of a PC in the body | the Body step refuses a line with a user folder (`C:\Users\<name>`, `/home/<name>`, `/Users/<name>`) or a Windows short name such as `ABCDEF~1`; `pr` runs the same `tools/pr_body.py` on the draft before `gh pr create`. A user name written alone: nothing |
| The final review | nothing: no approval is required, and an account that writes can enqueue |
| The plan and the council | nothing |
| The Budget of the PR itself | it runs the version of the PR, so a core PR that changes `.github/workflows/budget.yml` changes its own check; the gate marks each file of the group "Checks" of `REVIEW.md` |
| The checks in the merge queue | the Check, the Windows pytest, the Windows filter and the UI shots run on the merged code, with no step skipped for the paths a PR changes; the Budget and the Mutation run only on `pull_request`, and in the queue their jobs are skipped. The queue waits only for the required checks of the rule of `main` |
| The 3 pushes | `tools/own_change.py` gives each head an id, which a push that only merges the base keeps, also when it resolves a conflict, and a change of the merge outside its conflicts does not; the Pushes step counts the distinct ids, and the Proof step takes a verdict on an earlier head with the id of the head. A new PR starts the count again; nothing checks that its plan is smaller |

## Measure the cycle

```sh
uv run python tools/elevator.py
```

It prints the table Found in: what writing (`elevator/caught/`), each review round, the proof and the final review
found in merged PRs, by the `--found-in` of each finding. The row final-review is what escaped to the final review.
It is the data to change `rounds` in `review.toml`: a one-line `Kind: core` PR the owner asks for, reviewed with the
number of before, since the Body step reads `review.toml` of the base.

## Rules that came from real cases

| Rule | The case | Where it lives now |
|---|---|---|
| A fixed number of review rounds | ritmelli/ritmelli-legado#229 and ritmelli/ritmelli-legado#233 ran 17 and 16 rounds; ritmelli/ritmelli-legado#284 reached round 64 | `review.toml`; `REVIEW.md` |
| A finding only with its command and output, run again before the fix | reviews without proof planted guards for cases that never happen | "Findings" of `REVIEW.md`; `.claude/agents/reviewer.md` |
| The proof run by a verifier who did not write the code | #143 | `.claude/agents/verifier.md`; `pr-proof` |
| A core PR names the owner's request | #58 went in as `Kind: core` with no request, merged by hand | "Core" of `docs/CONTRIBUTING.md`; the Body step |
| The request of the final reviewer is written once, never copied from another PR | the request for #116 named the wrong `main` | `final-review` |
| The head is checked before the merge queue | a version nobody reviewed must not merge | `.claude/agents/final-reviewer.md` (`expectedHeadOid`) |
| The merge with `main` runs through the Check before the decision | two green PRs can turn `main` red together: #327 failed pyright with `main` | the gate of `final-review` |
| No local mutation over `src/ritmelli/app.py` or `src/ritmelli/machine/` | #195: a mutant there can act on the machine | `.claude/rules.md` |
| A proof gives the machine back as it found it | #132 | `.claude/rules.md`; "Every PR" of `REVIEW.md` |
| One scratch folder per agent, with four random digits | agents of the same PR, then two stages, wrote in one folder | `.claude/rules.md` |
| The branch of a PR closed without merge is deleted | a later run read the closed branch of an earlier one | the `stage` skill |
| A quiet machine for timed tests | ten workflows at once pushed tests past their 2 s (#163) | `.claude/agents/verifier.md` |
| A closing word before `#N`, anywhere in the body, closes that issue | #190 linked #103 through its Review section | `.claude/agents/pr-author.md` |
| PRs in parallel, even in the same file; the conflict is solved in the merge | the owner's order | the `stage` skill |
| A round that reads nothing reads the whole PR | a third round read an empty diff when the second found nothing, in the stage that wrote these workflows | "Rounds" of `REVIEW.md`; `pr-round` |
