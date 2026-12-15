export const meta = {
  name: 'pr-fix',
  description: 'One fix push to a PR that was held or that fails with the main of now, then one review round with no push and the proof again, unless the push only merged the base, with or without a conflict',
  whenToUse: 'dir is the absolute path of the top of the worktree of the PR, in a folder the session can reach: each agent runs every command there',
  phases: [
    { title: 'Fix', detail: 'the base merged in, the smallest fix, one push' },
  ],
}

const MODEL = args.model || 'opus'
const PR = args.pr

const WHY = args.reason === 'main-moved'
  ? 'Main moved after the proof, and the head fails with the main of now.'
  : 'The final reviewer or the verifier held the PR.'

const TEXT = { type: 'string' }
const LIST = { type: 'array', items: TEXT }
const FIXED = {
  type: 'object',
  properties: { in_dir: { type: 'boolean' }, prev_head: TEXT, head: TEXT, main_before: TEXT, next_round: { type: 'number' }, same_change: { type: 'boolean' }, turned_down: LIST, open: LIST },
  required: ['in_dir', 'prev_head', 'head', 'main_before', 'next_round', 'same_change', 'turned_down', 'open'],
}

phase('Fix')
const fix = await agent(`PR #${PR}, in the clone ${args.dir}, on the branch ${args.branch}. Its spec: ${args.spec}${args.section ? `, the section "${args.section}"` : ''}. A spec that starts with # is an issue of this repository: read it with \`gh issue view\`.
Run every command in ${args.dir}: each Bash call starts with \`cd "${args.dir}" &&\`, since the folder of a call does not carry to the next one, or uses \`git -C "${args.dir}"\`; read and write each file of the clone by its path under ${args.dir}.
${WHY} The spec of this fix push: ${args.fix}.

First run \`cd "${args.dir}" && git rev-parse --show-toplevel\`. When it fails, or does not print the folder ${args.dir}, however either path is spelled, stop there and return \`in_dir\` false with the other fields empty.
Otherwise run \`git fetch\`, then read the base, the head and the body of the PR once, with \`gh pr view ${PR} --json baseRefName,headRefOid,body\`, and use \`origin/<base>\`. Count the pushes after opening, as \`.claude/rules.md\` says.
That head is the head before, \`git merge-base <head> origin/<base>\` is main_before, and the next review round is the one after the highest \`Round <n>\` line of \`## Review\`.
Read the fix spec whole. Reproduce each failure it gives before you change anything: on the branch, \`git merge --no-commit origin/<base>\`, then what shows the failure, such as a \`run: uv ...\` step of \`.github/workflows/check.yml\`, never \`tools/check.py\`, which writes a tracked file. When none reproduces, run \`git merge --abort\`, push nothing, and return the full sha of the head before as the head after too.
When one reproduces, end the merge first: resolve each conflict inside its region, change nothing outside the conflicts, and commit it. When the merge alone fixes each failure, run \`uv run python tools/own_change.py origin/<base>\` with the head before and \`HEAD\` on its input: one id twice means the push only merged the base, also when it resolved a conflict, so push it with no review round and no new proof, wait for the checks, and return same_change true. Otherwise, at 3 pushes, push nothing: return the full sha of the head before as the head after too, and each failure of the fix spec in \`open\`, with "push limit: close the PR and start again with a smaller plan". Below 3, the smallest fix, the commits you need and one push, and wait for the checks. Record with \`--found-in proof\` each failed card item that the fix spec gives as a defect of the code, and nothing else: the final reviewer recorded the reasons of a hold. Do not touch the body: the proof closes it.
Before committing a fix, count the PR as the Size step does. Over 400 lines, leave the fix uncommitted, push nothing and return the original remote head as both heads. In \`open\`, give the count and affected files so the calling session can split the approved work under AGENTS.md without asking the owner again.
Return in_dir, the head before, the head after your push, main_before, the next review round, same_change, and the failures you turned down and the ones that stay open, each with why.`,
  { label: `fix:#${PR}`, phase: 'Fix', agentType: 'pr-author', schema: FIXED, model: MODEL })

if (!fix) throw new Error(`fix of #${PR}: the author returned nothing`)
if (!fix.in_dir) throw new Error(`fix of #${PR}: dir ${args.dir} is not the absolute path of the top of a worktree, or not a folder this session can reach`)
if (fix.head === fix.prev_head || fix.same_change) {
  return { fix }
}

const round = await workflow('pr-round', { ...args, n: fix.next_round, from: fix.prev_head, main_before: fix.main_before, push: false })
const proof = await workflow('pr-proof', args)

return { fix, round, proof }
