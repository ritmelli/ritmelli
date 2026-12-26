export const meta = {
  name: 'pr-proof',
  description: 'The proof of an open PR: a verifier that wrote no commit runs its card, then the author closes the review section and waits for the Budget',
  whenToUse: 'dir is the absolute path of the top of the worktree of the PR, in a folder the session can reach: each agent runs every command there',
  phases: [
    { title: 'Prove', detail: 'the verifier runs the proof card on the head of now and writes the verdict' },
    { title: 'Close', detail: 'one No open findings line, one line of the pushes, the citations, the Budget green' },
  ],
}

const MODEL = args.model || 'claude-opus-5-6'
const PR = args.pr

const BRIEF = `PR #${PR}, in the clone ${args.dir}, on the branch ${args.branch}. Its spec: ${args.spec}${args.section ? `, the section "${args.section}"` : ''}. A spec that starts with # is an issue of this repository: read it with \`gh issue view\`.
Run every command in ${args.dir}: each Bash call starts with \`cd "${args.dir}" &&\`, since the folder of a call does not carry to the next one, or uses \`git -C "${args.dir}"\`; read and write each file of the clone by its path under ${args.dir}.${args.fix ? `
After an earlier proof, a fix push came to this PR. The spec of that push: ${args.fix}.` : ''}`

const TEXT = { type: 'string' }
const LIST = { type: 'array', items: TEXT }
const ITEM = {
  type: 'object',
  properties: { item: TEXT, where: TEXT, command: TEXT, result: { type: 'string', enum: ['PASS', 'FAIL', 'NOT RUN'] }, output: TEXT },
  required: ['item', 'where', 'command', 'result', 'output'],
}
const PROVED = {
  type: 'object',
  properties: { in_dir: { type: 'boolean' }, verdict: { type: 'string', enum: ['PASS', 'FAIL'] }, head: TEXT, items: { type: 'array', items: ITEM }, body_updated: { type: 'boolean' } },
  required: ['in_dir', 'verdict', 'head', 'items', 'body_updated'],
}
const CLOSED = {
  type: 'object',
  properties: { ready: { type: 'boolean' }, head: TEXT, pushes: { type: 'number' }, open: LIST, failed: LIST },
  required: ['ready', 'head', 'pushes', 'open', 'failed'],
}

phase('Prove')
const proof = await agent(`${BRIEF}

First run \`cd "${args.dir}" && git rev-parse --show-toplevel\`. When it fails, or does not print the folder ${args.dir}, however either path is spelled, stop there and return \`in_dir\` false, the verdict FAIL and the other fields empty.
Otherwise run the proof card of the spec on the head of now of the PR. Read the base and the head once, with \`gh pr view ${PR} --json baseRefName,headRefOid\`, and use \`origin/<base>\`.${args.note ? `
The card was corrected after an earlier proof: ${args.note}
Run the corrected card.` : ''}
Return the verdict, the full sha of the head, each item, and whether you updated the body.`,
  { label: `prove:#${PR}`, phase: 'Prove', agentType: 'verifier', schema: PROVED, model: MODEL, effort: 'xhigh' })

if (proof && !proof.in_dir) throw new Error(`proof of #${PR}: dir ${args.dir} is not the absolute path of the top of a worktree, or not a folder this session can reach`)

phase('Close')
const close = proof && await agent(`${BRIEF}

Close the body of the PR. Change only the body, with \`gh pr edit ${PR} --body-file\`: commit nothing and push nothing.
- Under \`## Review\`, take out each line that starts with \`No open findings\` and each line "<n> pushes after opening; head \`<sha7>\`.".
- At the end of \`## Review\`, after the last Round line and right before the attribution line, write \`No open findings.\` once. When the Round line of each finding still open says "left open after the third push", write \`No open findings, besides #<n>, ...\` in its place, with the issue of each. Write neither while another finding is still open: one that a Round line left open, with "push limit" or "no push in this round", and that no later Round line fixed.
- Right after, write one line "<n> pushes after opening; head \`<sha7>\`.", with the pushes counted as \`.claude/rules.md\` says and the first 7 characters of the head of now.${args.fix ? `
- Under the lines at the top of the body, before its first \`##\` section, write one paragraph on the fix push: what the base brought, or what the hold changed. Fix each fact of the body that the push made stale, such as the lines and the cuts.` : ''}
- After \`git fetch\`, run \`uv run python tools/check_citations.py <head>\` with the body on its standard input, and fix each citation it prints.
- Wait for the Budget run of your last edit (\`gh run list --workflow budget.yml --branch ${args.branch} --event pull_request\`), once a minute, up to 25 minutes.
Return ready only when each step of that run passed; otherwise return the steps that failed. Return also the head, the pushes and the findings still open.`,
  { label: `close:#${PR}`, phase: 'Close', agentType: 'pr-author', schema: CLOSED, model: MODEL, effort: 'xhigh' })

return { proof, close }
