# Rules for every agent of a workflow

- Work only in the clone or the worktree the workflow names, on the branch it names. Never push to `main`, merge,
  enqueue (the final reviewer only, when its workflow says so), use `--admin` or a bypass, force-push, rebase a branch
  already pushed, or change a setting of the repository. To bring `main` in, merge `origin/main`.
- The scratch folder sits outside the clone: a new folder under the scratchpad of your session or the temp folder of
  the system, named `<id>-<step>-<four random digits>`. Delete only what you created. Why: `tools/check.py` counts a
  new file of the clone as a file of the PR.
- Count the pushes as the Pushes step of the Budget counts them. Write `tools/own_change.py` and `tools/check.py` of
  `origin/<base>` to your scratch folder with `git show origin/<base>:./tools/<name>`, from the root of the clone. The
  heads of the Budget runs of the branch since the PR opened, plus the head of now, on the input of
  `uv run python <scratch>/own_change.py origin/<base>`, give one id each, and the pushes are the distinct ids minus
  one. Read the runs with `gh api` on the runs of `budget.yml`, as the step does. Never trust a count another agent
  handed you.
- After the third push, and never before it, a finding that needs a change in the diff may stay open when it is one of
  these two. Any other closes the PR.
  - Its fix changes neither what the app does nor the result of a test, such as a repeated line or value in a test, a
    name, or a text that only people who write code read. A test that passes with the code broken is not one of these.
  - `main` already has it, and the PR does not make it worse.

  The author records it, and its `Round <n>` line names the issue and says "left open after the third push". When no
  other finding is open, `No open findings, besides #<n>, ...` takes the place of `No open findings.`. The final
  reviewer decides whether it holds the PR.
- A proof or a test that changes the machine writes down first what it will change, undoes it at the end, also when it
  fails, and checks that it is back. Never touch an installed Ritmelli or its data folder: use a copy.
- Never run `tools/mutation/mutate.py` on your machine over a commit that changes `src/ritmelli/app.py` or
  `src/ritmelli/machine/`: a mutant there can act on the machine (#195). The Mutation check of the PR runs it.
- Never end a process you did not start. Wait for checks with `gh pr checks`: the first read 5 minutes after the push,
  then one every 5 minutes, until each required check is listed for the head and has ended: `Check`, `Budget`,
  `Windows pytest`, `Windows filter`, `Mutation` and `UI shots`. One that is not listed yet has not ended. Only when
  one is not listed, read `gh pr view --json mergeable` too: on `CONFLICTING`, stop waiting and say so, because GitHub
  starts no `pull_request` run for a PR in conflict.
