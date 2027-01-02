export const meta = {
  name: 'final-review',
  description: 'Check a PR and prepare the final review request for T3 Code',
  phases: [
    { title: 'Gate', detail: 'the author, the required checks, the conflicts, the body with the tools of main, the merge with main' },
    { title: 'Request', detail: 'The calling session sends the review to Codex through delegate_task' },
  ],
}

const PR = args.pr
const SPEC = args.section ? `${args.spec}, the section "${args.section}"` : args.spec
const ENQUEUE = args.enqueue === true

const LIST = { type: 'array', items: { type: 'string' } }
const GATE = {
  type: 'object',
  properties: { ok: { type: 'boolean' }, head: { type: 'string' }, body: { type: 'string' }, reasons: LIST, changes_a_check: LIST, combined: LIST },
  required: ['ok', 'head', 'body', 'reasons', 'changes_a_check', 'combined'],
}

phase('Gate')
const gate = await agent(`Read \`AGENTS.md\` first and follow it.

You are the gate of the final review of PR #${PR}. You are mechanical: you judge no code, and you write nothing on GitHub. Run each command in a Bash call of its own. Make a scratch folder outside the clone, under the scratchpad of your session or the temp folder of the system, named final-review-${PR}-gate-<four random digits>, and write in no other.

First run \`git fetch origin main pull/${PR}/head\`. Then run the steps in order and stop at the first that fails, with its reason. Step 5 runs always, also after a step that failed.
1. \`gh api repos/{owner}/{repo}/pulls/${PR}\` gives \`author_association\`, the head sha and the body; write the body to a file of your scratch folder. An \`author_association\` other than OWNER, MEMBER or COLLABORATOR fails with "outside author: the owner's triage".
2. \`gh pr checks ${PR} --required --json name,bucket,event\`: \`Check\`, \`Budget\`, \`Windows pytest\`, \`Windows filter\`, \`Mutation\` and \`UI shots\` are each there, in the bucket \`pass\` and the event \`pull_request\`. One missing, pending, skipped or failed fails the step, with its name.
3. \`gh pr view ${PR} --json mergeable\` gives \`MERGEABLE\`. \`CONFLICTING\` fails with "conflict with main: run pr-fix with reason main-moved".
4. Write \`tools/pr_body.py\`, \`tools/check_citations.py\`, \`tools/own_change.py\`, \`tools/check.py\`, \`review.toml\` and \`.github/uncounted-paths.txt\` of main to your scratch folder with \`git show origin/main:./<path>\`, from the root of the clone: the \`./\` keeps Git Bash from rewriting a path that starts with a dot. Then check the body with them:
   - \`uv run python <scratch>/pr_body.py <scratch>/review.toml origin/main <head>\`, with the body on its input, prints nothing and exits with 0;
   - \`uv run python <scratch>/check_citations.py <head>\`, with the body on its input, prints nothing and exits with 0;
   - \`git diff --numstat origin/main...<head> -- . ':(exclude)<path>'\`, with one exclude per line of the uncounted paths, adds up to at most 400 lines, added plus removed;
   - the last line under \`## Proof\` that is not empty and not a whole-line \`<!-- -->\` comment is \`Verdict: PASS on\` and 7 to 40 characters that start the head, or that name an earlier head for which \`uv run python <scratch>/own_change.py origin/main\`, with that head and the head on its input, prints one id twice.
5. \`changes_a_check\`: each file of \`git diff --name-only origin/main...<head>\` that matches a path of the group "Checks" of \`REVIEW.md\` of main (\`git show origin/main:./REVIEW.md\`).
6. The merge with main, built from the root of the clone: \`git merge-tree --write-tree origin/main <head>\` gives the tree, and an exit of 1 fails with "conflict with main: run pr-fix with reason main-moved". Then \`git commit-tree <the tree> -p origin/main -p <head> -m "final review of #${PR}: main and the head"\` gives the merge. Then \`git worktree add --detach <scratch>/merged <the merge>\`. Run no git command inside it: \`cd\` before git, or \`git -C\`, asks for an approval this session cannot give. Run each \`run: uv ...\` line of its \`.github/workflows/check.yml\`, in order, with the settings of the repository and no timeout of your own, as \`cd <scratch>/merged && <the line> > <scratch>/check-<n>.log 2>&1\`, where \`<n>\` is its place in that order: the file keeps the whole output, and nothing cuts it with \`tail\` or \`head\`. Read a failure in its file, not at its end. For pytest and \`tools/proof/prove.py\`, \`grep -n -E '^(FAIL|ERROR)|^=+ .*[0-9]+ (failed|errors?)|^_+ [^_ ].* _+$|^E ' <the file>\` gives the lines that say what failed: the \`FAIL\` lines of the items of \`prove.py\`; of pytest, the \`FAILED\` and \`ERROR\` lines, the summary, the header of each failure, which names its test, and the \`E\` lines under that header, which keep the reason that pytest cuts off a \`FAILED\` line outside CI. For any other command, read the file whole. A test that failed only on its time runs once more, alone, and an item of \`prove.py\` that failed only on its time runs once more with only its script, each from \`<scratch>/merged\` like its first run: a test as \`cd <scratch>/merged && uv run pytest <its id> > <scratch>/check-<n>-again.log 2>&1\`; an item of \`prove.py\` as \`cd <scratch>/merged && uv run python tools/proof/prove.py --scripts <scratch>/once > <scratch>/check-<n>-again.log 2>&1\`, that folder holding only a copy, taken from \`<scratch>/merged\`, of the script its line names, at \`<subject>/<name>.proof.toml\`, or nothing for a line that names no script; whatever that folder holds, \`prove.py\` also runs every item of \`every command\`. Only on its time is what the lines of its failure say, never a guess: for a test, an \`E\` line under its header that says \`Failed: Timeout\`; for an item of \`prove.py\`, \`timed out\` or \`in <seconds> s\` on its \`FAIL\` line. Any other failure fails the step, and so does any failure of that second run, also one on its time or of an item of \`every command\`. A failed step gives the command and the lines of its file that say what failed, copied from the file. At the end, also after a failure, \`git worktree remove --force <scratch>/merged\`; when that fails, \`rm -rf <scratch>/merged\` and \`git worktree prune\`. Then \`ls <scratch>/merged\` fails, and \`git worktree list\` no longer shows it.

Return ok, true only when the six steps passed; the head and the body of step 1, word for word; the reasons; changes_a_check; and combined, each command of step 6 with its exit code, or why it did not run.`,
  { label: `gate:${PR}`, phase: 'Gate', schema: GATE, model: 'claude-opus-5-6', effort: 'xhigh' })

if (!gate || !gate.ok) {
  log(`PR #${PR} stopped at the gate: ${gate ? gate.reasons.join('; ') : 'the gate did not answer'}`)
  return { pr: PR, gate }
}

phase('Request')
const review = {
  role: 'review',
  target: {
    providerInstanceId: 'codex',
    model: 'gpt-6.3-astra',
    options: { reasoningEffort: 'xhigh' },
  },
  task: `Read and follow .claude/agents/final-reviewer.md in the project checkout.
PR #${PR}, head ${gate.head}. Its spec: ${SPEC}. enqueue: ${ENQUEUE}.

The gate passed. The files of the diff that change a check (changes_a_check): ${gate.changes_a_check.join(', ') || 'none'}.
The merge with main ran: ${gate.combined.join('; ')}.

The body the gate read:
${gate.body}`,
}

log('Send review to delegate_task in T3 Code. The PR still needs a decision.')
return { pr: PR, gate, review }
