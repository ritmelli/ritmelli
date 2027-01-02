export const meta = {
  name: 'pr',
  description: 'A PR from its spec to its proof: the author writes it, three reviewers read it, the author opens it, then the other review rounds and the proof',
  whenToUse: 'dir is the absolute path of the top of the worktree of the PR, in a folder the session can reach: each agent runs every command there, so one session runs a whole wave. With pr, it skips Write and takes a PR that exists',
  phases: [
    { title: 'Write', detail: 'the author writes the PR in one commit, with no push' },
    { title: 'Round 1', detail: 'three reviewers, one lens each' },
    { title: 'Open', detail: 'the author fixes, pushes and opens the PR, or adds the Round 1 line to a PR that exists' },
  ],
}

const MODEL = args.model || 'claude-opus-5-6'
const ID = args.id
const PR = args.pr
const BASE = args.base || 'main'

const BRIEF = `The PR "${ID}", in the clone ${args.dir}, on the branch ${args.branch}. Its spec: ${args.spec}${args.section ? `, the section "${args.section}"` : ''}. A spec that starts with # is an issue of this repository: read it with \`gh issue view\`.
Run every command in ${args.dir}: each Bash call starts with \`cd "${args.dir}" &&\`, since the folder of a call does not carry to the next one, or uses \`git -C "${args.dir}"\`; read and write each file of the clone by its path under ${args.dir}.${args.context ? `
Read also, before you start: ${args.context}` : ''}
In a core PR, the line right after \`Kind: core\` is the owner's request${args.request ? `, exactly:
${args.request}` : ', as the spec gives it.'}`

const HERE = `First run \`cd "${args.dir}" && git rev-parse --show-toplevel\`. When it fails, or does not print the folder ${args.dir}, however either path is spelled, stop there and return \`in_dir\` false with the other fields empty.`
const AWAY = `dir ${args.dir} is not the absolute path of the top of a worktree, or not a folder this session can reach`

const LENSES = [
  { id: 'faithful', text: 'The PR does exactly what its spec says. Each claim about code it ports matches the original at file:line, and each decision the spec or its plan took holds. Look for what the spec asks for and the PR lacks, and for a cut that removes what protects a case that happened.' },
  { id: 'smallest', text: 'Look for what the spec does not ask for: own code where a library or a setting would do, a file too many, swollen text, a test that reads source as text, more scenarios than the repository allows. Point at what leaves. In the tests the PR adds or grows (tests it only moves or renames do not count), ask only for fewer or smaller tests, never for more coverage: a test the spec or the card asks for and that is missing belongs to the faithful lens, and the scenario of the input that broke a fix is a rule of the repository. Flag the test that would still pass with the code broken (undo the rule in a copy and run it), the one that repeats another, and the one that checks its own fake.' },
  { id: 'works', text: 'Run `uv run python tools/check.py` and the author\'s local proof again in the clone. Then try the real use the spec protects (the command called as pc, phone or remote would call it, with fake effects, never on the real registry or services of this machine) and see whether the code gets it right, the order and the reply too. A bug that would reach a person using the app is a blocker.' },
]

const TEXT = { type: 'string' }
const LIST = { type: 'array', items: TEXT }
const WRITTEN = {
  type: 'object',
  properties: {
    in_dir: { type: 'boolean' },
    commit: TEXT,
    files: LIST,
    lines: { type: 'number' },
    check: TEXT,
    cuts: { type: 'array', items: { type: 'object', properties: { what: TEXT, why: TEXT }, required: ['what', 'why'] } },
    local_proof: { type: 'array', items: { type: 'object', properties: { item: TEXT, command: TEXT, result: TEXT }, required: ['item', 'command', 'result'] } },
    departures: LIST,
    pending: LIST,
    title: TEXT,
    body: TEXT,
  },
  required: ['in_dir', 'commit', 'files', 'lines', 'check', 'cuts', 'local_proof', 'departures', 'pending', 'title', 'body'],
}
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
const OPENED = {
  type: 'object',
  properties: { pr: { type: 'number' }, head: TEXT, pushes: { type: 'number' }, rounds: { type: 'number' }, open: LIST, patterns: LIST },
  required: ['pr', 'head', 'pushes', 'rounds', 'open', 'patterns'],
}

let written = null
if (!PR) {
  phase('Write')
  written = await agent(`${BRIEF}

${HERE}
Otherwise write the PR on the branch ${args.branch}. When it does not exist yet, create it from origin/${BASE} with \`git switch -c\`.
Run \`uv run python tools/check.py\`, and of the proof card only the items that change nothing outside ${args.dir}: no PR, no session, no push. They are not the proof. Make one commit, with \`elevator/caught/<branch>.json\` in it, and no push.
Count the lines from origin/${BASE}.
Run \`uv run python tools/check_citations.py HEAD\` with the draft body on its standard input, and fix each citation it prints.
Return the commit, the files, the lines, the result of the Check, each cut with why, the local proof, each departure from the spec with why, what is pending, and the draft title and body of the PR, with no Round line yet.`,
    { label: `write:${ID}`, phase: 'Write', agentType: 'pr-author', schema: WRITTEN, model: MODEL, effort: 'xhigh' })
  if (!written) throw new Error(`${ID}: the author returned nothing`)
  if (!written.in_dir) throw new Error(`${ID}: ${AWAY}`)
  if (written.lines > 400) throw new Error(`${ID} needs ${written.lines} lines. No PR opened. The calling session must split the approved work under AGENTS.md without asking the owner again. Files: ${written.files.join(', ')}`)
}

phase('Round 1')
const READ = PR
  ? `Otherwise run \`git fetch\`, then read the base and the head of the PR once, with \`gh pr view ${PR} --json baseRefName,headRefOid\`, and use \`origin/<base>\`. Read the whole PR, \`git diff origin/<base>...<head>\`, and its body (\`gh pr view ${PR} --json body\`).`
  : `Otherwise read the commit of the author on the base ${BASE}, \`git diff origin/${BASE}...${written.commit}\`. The PR is not open yet: what the author returned holds the draft of its title and body.
${JSON.stringify(written, null, 2)}`
const reviews = await parallel(LENSES.map(lens => () => agent(`${BRIEF}

You are a reviewer of review round 1. Your lens: ${lens.text}
${HERE}
${READ}
Read also the code around it that you need. Return the base, the full sha of the head you read, the findings, the patterns and your walk of \`REVIEW.md\`.`,
  { label: `round-1:${ID}:${lens.id}`, phase: 'Round 1', agentType: 'reviewer', schema: REVIEWED, model: MODEL, effort: 'xhigh' })))
reviews.forEach((review, i) => { if (!review) throw new Error(`review round 1 of ${ID}: the reviewer with the lens ${LENSES[i].id} returned nothing`) })
if (reviews.some(review => !review.in_dir)) throw new Error(`review round 1 of ${ID}: ${AWAY}`)

phase('Open')
const read = PR ? reviews[0].head : written.commit
const base = PR ? reviews[0].base : BASE
const FOUND = reviews.map((review, i) => ({ lens: LENSES[i].id, findings: review.findings }))
const PATTERNS = reviews.flatMap(review => review.patterns)
const TASK = PR
  ? `Editing the body and pushing to the branch are two rights. A fix of code goes in one commit and one push; then wait for the checks. When this account cannot push to the branch, because \`gh pr view ${PR} --json isCrossRepository,maintainerCanModify\` gives a fork that maintainers cannot modify, or \`gh api repos/{owner}/{repo} --jq .permissions.push\` gives false, this review round has no push: change only the body, and no file of the clone.`
  : `Then push the branch and open the PR with \`gh pr create --base ${base}\`, with the title and the body the author drafted, brought up to date with the fixes:
${JSON.stringify({ title: written.title, body: written.body }, null, 2)}
The PR makes the body public, so before \`gh pr create\` run \`uv run python tools/pr_body.py review.toml origin/${base} HEAD\` with that body on its input. Fix each line it prints, such as a local path of a PC. Only the lines on the rounds still to come and on "No open findings." wait for the last round.
Then wait for the checks.`
const opened = await agent(`${BRIEF}

The three reviewers of review round 1 read the head ${read}, on the base origin/${base}, and found:
${JSON.stringify(FOUND, null, 2)}
Fix them. ${TASK}
Once the PR is open, record them with \`--found-in round-1\`.
\`## Review\` of the body gets, right before the attribution line, the line "Round 1 on \`${read.slice(0, 7)}\`, three reviewers:" with what you fixed, what you turned down and why, and what stays open and why.${PATTERNS.length ? `
The patterns of the reviewers, to record with \`--found-in round-1\`:
${JSON.stringify(PATTERNS, null, 2)}` : ''}
Return the number of the PR, its head, the pushes after opening, counted as \`.claude/rules.md\` says, the findings that stay open, each with why, the issues you recorded for the patterns of the reviewers, none when they gave none, and the \`rounds\` that \`git show origin/${base}:review.toml\` sets.`,
  { label: `open:${ID}`, phase: 'Open', agentType: 'pr-author', schema: OPENED, model: MODEL, effort: 'xhigh' })
if (!opened) throw new Error(`review round 1 of ${ID}: the author returned nothing`)

const patterns = [...opened.patterns]
const pending = state => ({ id: ID, pr: opened.pr, head: state.head, pushes: state.pushes, rounds: opened.rounds, proof: null, patterns, open: state.open })
if (opened.open.length) return pending(opened)

const CHILD = { pr: opened.pr, dir: args.dir, branch: args.branch, spec: args.spec, section: args.section, model: MODEL }
let state = opened
let from = read
for (let n = 2; n <= opened.rounds; n++) {
  const round = await workflow('pr-round', { ...CHILD, n, from })
  patterns.push(...round.patterns)
  if (round.open.some(item => item.startsWith('Split required:'))) return pending(round)
  state = round
  from = round.read
}
const proof = await workflow('pr-proof', CHILD)
if (proof.close) state = proof.close

return { id: ID, pr: opened.pr, head: state.head, pushes: state.pushes, rounds: opened.rounds, proof, patterns }
