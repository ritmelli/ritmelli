---
name: stage
description: Run a stage of ritmelli with the workflows of .claude/workflows/: plan it, put the plan to a council, open the PRs of each wave, send ready PRs to the final review, fix a HOLD or a PR that main moved past, and resume a stage on a new machine. Use when asked to plan, run, continue or resume a stage, or to handle a PR of a stage.
---

# Run a stage

Read `AGENTS.md` and `.claude/rules.md` first, and follow them. `docs/process.md` says why each step is there; this
file has only the steps.

Run each command as written, in a Bash call of its own. A command for a worktree runs in it, as the workflows do: the
call starts with `cd "<the worktree>" &&`, or uses `git -C "<the worktree>"`. In quotes, bash expands no `~`: give the
worktree by its absolute path, here and as `dir`.

## 1. Where you are

- A clone of the repository, on `main`, up to date: Claude Code finds the workflows by name from the clone it runs in.
- The plan on your machine, in a folder of yours outside the clone, as `docs/process.md` says.
- One session for the whole stage: Claude Code opened in the clone with `--add-dir <the folder of the plan>`, or a
  T3 Code project on the clone, where the council and final review run, with the folder of the plan among its extra folders.

## 2. A stage

Open a stage only when the change needs a plan (`docs/process.md`). A change that needs none has an issue for spec and
goes straight to the workflow `pr`.

1. Write the context next to the plan: the owner's order and the decisions taken.
2. Run the workflow `stage-plan`.
3. Run the council (step 3).
4. The owner approves the plan or delegates it. The top of the plan records the owner's words.

## 3. The council

From inside T3 Code, with its three providers set up. There is no other way: no `codex` or `gemini` command.

1. Check the three with `orchestrator_capabilities`. One of them missing: stop and say which. Never swap a member.
2. Send one request, the same to the three, each by a new `delegate_task` with `role: "review"` and high effort, in
   parallel: Claude Opus (`claude-opus-5-5`), GPT Astra (`gpt-6.3-astra`, in Codex) and Gemini (`gemini-4-neon`, in
   Antigravity). The request, in this order:
   - "Review only. Do not edit a file, commit, push, comment on GitHub, run the app or start a subagent."
   - What is reviewed, and where.
   - The material, read-only.
   - "Check each claim in the code: a wrong claim about the code is a serious finding."
   - `## Facts`, `## Closed decisions`, `## Already turned down`.
   - "How to answer: a score from 0 to 10, a summary in two sentences, then the findings, most serious first, each
     with where in the plan, its severity (blocker, should or nit), the problem with its proof (file:line or the
     command and its output) and the exact fix. Without findings, write: no findings."
3. Then one agent, Opus at xhigh effort:
   - reproduces each finding in the code, in a table: finding, command, short output, decision;
   - applies what is real to the plan, with the smallest change;
   - puts the rest under "Refused findings", with the reason;
   - writes at the top of the plan the line of the round: each member's score and how many findings went in.
4. One round.

## 4. A wave

The session of the stage runs the whole wave. For each PR of the plan whose waits are all on `main`, all at once:

1. `git worktree add <the folder of the plan>/<stage>-<id> -b <stage>-<id> origin/main`, such as the branch `e4-w7`
   for the PR W7 of stage 4. The worktree goes in the folder of the plan: a session can `cd` only into its own folders.
2. Run the workflow `pr` by name with `id`, `spec`, `section`, `context`, `request`, `dir` (the absolute path of
   the worktree) and `branch`. Each agent of a workflow runs every command in `dir`.

A PR whose spec changes `.claude/`: whoever runs the stage approves the write to `.claude/` when the session asks.

Never send a message to an agent of a running workflow: it starts a copy that writes the same files.

## 5. A PR ready for the final review

`Verdict: PASS` on the head, or on an earlier head that the Proof step of the `Budget` takes, and every check green:
run `final-review` with `enqueue: true`, unless the owner said otherwise for that PR.
Follow "Final review" in AGENTS.md to get the decision. The gate alone never authorizes a merge.

## 6. A PR that stopped

- A HOLD: write the fix spec next to the plan (what happened, what goes in, the card), then run `pr-fix` with
  `reason: hold` and `fix` the fix spec.
- A PR that conflicts or fails with `main`: a fix spec the same way, and `pr-fix` with `reason: main-moved`.
- A proof that failed because the card was wrong: add a "Correction" to the spec, then run `pr-proof` with `note`.
- A proof that failed because the code was wrong: a fix spec that names the failed item as found in `proof`, and
  `pr-fix` with `reason: hold`.

Each of these runs in the same session, with `dir` set to the worktree of the PR, as in step 4.

## 7. A PR closed without merge

Delete its branch: an old branch misled a later run.

## 8. Resume

List the PRs of the stage:

```sh
gh pr list --state all --limit 1000 --search "head:<stage>-" --json number,headRefName,state,mergeable,body
```

The list stops at 1000 PRs. If it holds 1000, stop and say so: the table needs the whole stage.

For each id of the plan, run what the first matching row says:

| What GitHub shows | What to run |
|---|---|
| merged | nothing |
| in the merge queue (`isInMergeQueue`, below) | nothing: wait for it to leave; never enqueue it again |
| open, a "Pre-merge review: on hold." comment after the last push | `pr-fix`, `reason: hold` |
| open, `mergeable` is `CONFLICTING`, or a check other than `Budget` is red | `pr-fix`, `reason: main-moved` |
| open, `## Review` short of a `Round <n>` line for each round that `rounds` of `review.toml` sets | `pr-round` with `n` the next round and `from` the sha of the last `Round` line; a `Round` line with no sha: `from` is `git merge-base origin/<base> <head>`, and the round reads the whole PR |
| open, `## Proof` still "Pending: ..." | `pr-proof` |
| open, `Verdict: FAIL` on the head | read the failed item: a wrong card gets a "Correction" in the spec and `pr-proof` with `note`; wrong code gets a fix spec and `pr-fix` with `reason: hold` |
| open, a `Verdict` on a head that is not the head of now, and a red Proof step of the `Budget` | `pr-round` with `n` the round after the last `Round` line and `from` the sha of the `Verdict`, then `pr-proof` |
| open, `Verdict: PASS`, every check green | `final-review` |
| a branch with no PR | keep it: `git log origin/main..origin/<branch>` shows its work; the maintainer says whether `pr` resumes on it or it goes, and only then is it deleted |
| nothing, its waits on `main` | `pr` |

The merge queue, for PR `<n>`:

```sh
gh api graphql -f query='query { repository(owner: "ritmelli", name: "ritmelli") { pullRequest(number: <n>) { isInMergeQueue } } }'
```

Before a workflow runs on an open PR, rebuild its worktree from GitHub: `git fetch origin <headRefName>`, then
`git worktree add <the folder of the plan>/<headRefName> <headRefName>`, and run the workflow in the same session, with
`dir` set to that worktree, as in step 4. Count the pushes as `.claude/rules.md` says; never remember them.

## 9. Never

Merge, use `--admin`, or change a setting of the repository.
