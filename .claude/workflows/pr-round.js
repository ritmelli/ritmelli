export const meta = {
  name: 'pr-round',
  description: 'One review round of an open PR: one reviewer, then the author records, fixes and writes the line of the round',
  whenToUse: 'dir is the absolute path of the top of the worktree of the PR, in a folder the session can reach: each agent runs every command there',
  phases: [
    { title: 'Round', detail: 'one reviewer on what changed since the review round before, then the author' },
  ],
}

const MODEL = args.model || 'claude-opus-5-6'
const N = args.n
const PR = args.pr
const FOUND_IN = `round-${N}`

const BRIEF = `PR #${PR}, in the clone ${args.dir}, on the branch ${args.branch}. Its spec: ${args.spec}${args.section ? `, the section "${args.section}"` : ''}. A spec that starts with # is an issue of this repository: read it with \`gh issue view\`.
Run every command in ${args.dir}: each Bash call starts with \`cd "${args.dir}" &&\`, since the folder of a call does not carry to the next one, or uses \`git -C "${args.dir}"\`; read and write each file of the clone by its path under ${args.dir}.`

const READ = args.main_before
  ? `This review round follows a push that merged the base into the PR. Compare the diff of the PR before that push, \`git diff ${args.main_before} ${args.from}\`, with the diff of the PR now, \`git diff origin/<base>...<head>\`. Review only what changed between the two, the merge resolution and the fix, and not the code the base brought.`
  : `Read what changed since the review round before, \`git diff ${args.from}..<head>\`. When that diff is empty, read the whole PR, \`git diff origin/<base>...<head>\`.`

const TEXT = { type: 'string' }
const LIST = { type: 'array', items: TEXT }
const FINDING = {
  type: 'object',
  properties: { file: TEXT, line: TEXT, kind: { type: 'string', enum: ['bug', 'leftover', 'rule'] }, severity: { type: 'string', enum: ['blocker', 'should', 'nit'] }, problem: TEXT, command: TEXT, output: TEXT, fix: TEXT },
  required: ['file', 'line', 'kind', 'severity', 'problem', 'command', 'output', 'fix'],
}
const PATTERN = {
  type: 'object',
  properties: { file: TEXT, line: TEXT, pattern: TEXT, command: TEXT, output: TEXT },
  required: ['file', 'line', 'pattern', 'command', 'output'],
}
const REVIEWED = {
  type: 'object',
  properties: {
    in_dir: { type: 'boolean' },
    base: TEXT,
    head: TEXT,
    findings: { type: 'array', items: FINDING },
    patterns: { type: 'array', items: PATTERN },
    review_md: { type: 'array', items: { type: 'object', properties: { item: TEXT, occurs: { type: 'boolean' } }, required: ['item', 'occurs'] } },
  },
  required: ['in_dir', 'base', 'head', 'findings', 'patterns', 'review_md'],
}
const DONE = {
  type: 'object',
  properties: { head: TEXT, pushes: { type: 'number' }, turned_down: LIST, open: LIST, patterns: LIST },
  required: ['head', 'pushes', 'turned_down', 'open', 'patterns'],
}

phase('Round')
const review = await agent(`${BRIEF}

You are the one reviewer of review round ${N}, with no lens of its own. First run \`cd "${args.dir}" && git rev-parse --show-toplevel\`. When it fails, or does not print the folder ${args.dir}, however either path is spelled, stop there and return \`in_dir\` false with the other fields empty. Otherwise run \`git fetch\`, then read the base and the head of the PR once, with \`gh pr view ${PR} --json baseRefName,headRefOid\`, and use \`origin/<base>\`.
${READ}
Read also the code around it that you need, and \`## Review\` of the body (\`gh pr view ${PR} --json body\`).
Return the base, the full sha of the head you read, the findings, the patterns and your walk of \`REVIEW.md\`.`,
  { label: `round-${N}:#${PR}`, phase: 'Round', agentType: 'reviewer', schema: REVIEWED, model: MODEL, effort: 'xhigh' })
if (!review) throw new Error(`review round ${N} of #${PR}: the reviewer returned nothing`)
if (!review.in_dir) throw new Error(`review round ${N} of #${PR}: dir ${args.dir} is not the absolute path of the top of a worktree, or not a folder this session can reach`)

const LINE = `Round ${N} on \`${review.head.slice(0, 7)}\``
const FOUND = review.findings.length > 0
const TASK = FOUND
  ? `The reviewer of review round ${N} read the head ${review.head}, on the base origin/${review.base}, and found:
${JSON.stringify(review.findings, null, 2)}
Fix them, and record with \`--found-in ${FOUND_IN}\`. ${args.push === false ? 'This review round has no push: change only the body, and no file of the clone.' : 'A fix of code goes in one commit and one push; then wait for the checks.'}
Add to \`## Review\` of the body, right before the attribution line, the line "${LINE}:" with what you fixed, what you turned down and why, and what stays open and why (\`gh pr edit ${PR} --body-file\`).`
  : `The reviewer of review round ${N} read the head ${review.head} and found nothing. Add to \`## Review\` of the body, right before the attribution line, the line "${LINE}: one reviewer. No findings." (\`gh pr edit ${PR} --body-file\`).`
const PATTERNS = review.patterns.length ? `\nThe patterns of the reviewer, to record with \`--found-in ${FOUND_IN}\`:\n${JSON.stringify(review.patterns, null, 2)}` : ''

const done = await agent(`${BRIEF}

${TASK}${PATTERNS}
Return the head after this review round, the pushes after opening, counted as \`.claude/rules.md\` says, the findings you turned down and the ones that stay open, each with why, and the issues you recorded for the patterns of the reviewer, none when it gave none.`,
  { label: `round-${N}:#${PR}:author`, phase: 'Round', agentType: 'pr-author', schema: DONE, model: MODEL, effort: 'xhigh' })
if (!done) throw new Error(`review round ${N} of #${PR}: the author returned nothing`)

return { read: review.head, findings: review.findings, ...done }
