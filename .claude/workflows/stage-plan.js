export const meta = {
  name: 'stage-plan',
  description: 'Plan one front of a stage: the map, the plan, three refuters and one pass that fixes the plan',
  phases: [
    { title: 'Map', detail: 'what the design asks, what main has, the code to port with file:line' },
    { title: 'Plan', detail: 'the PRs, each with its kind, its lines and its proof card' },
    { title: 'Refute', detail: 'three refuters, one lens each' },
    { title: 'Fix', detail: 'one pass, and the final plan' },
  ],
}

const MISSING = ['front', 'title', 'scope', 'out'].filter(name => !args?.[name])
if (MISSING.length) throw new Error(`stage-plan: args lacks ${MISSING.join(', ')}`)

const MODEL = args.model || 'claude-opus-5-6'
const MAP = `${args.out}/map.md`
const PLAN = `${args.out}/PLAN.md`

const BRIEF = `Read \`AGENTS.md\` first and follow it.

You work on the front "${args.front}" of a stage: ${args.title}.
${args.scope}
${args.context || ''}

Read-only material: ${args.sources || 'this repository'}.
Change no repository, clone or file outside ${args.out} and a scratch folder of your own. Other workflows run at the same time: make your scratch folder outside any clone, in the scratch folder of your session or the temp folder of the system, named ${args.front}-<step>-<4 digits>, and write in no other.
Never run the installed app. Publish nothing and comment on nothing: gh only reads. Never write the value of a secret or a key.
Write in the language ${args.language || 'en'}, in short sentences, each new term with an example. Mark what you read as [read file:line] and what you concluded as [inference].`

const REFUTED = {
  type: 'object',
  properties: {
    verdict: { type: 'string', enum: ['NO DEFECT IN THIS LENS', 'DEFECTS'] },
    defects: { type: 'array', items: { type: 'object', properties: { where: { type: 'string' }, problem: { type: 'string' }, fix: { type: 'string' } }, required: ['where', 'problem', 'fix'] } },
  },
  required: ['verdict', 'defects'],
}
const LIST = { type: 'array', items: { type: 'string' } }
const PR = {
  type: 'object',
  properties: { id: { type: 'string' }, wave: { type: 'number' }, title: { type: 'string' }, kind: { type: 'string' }, lines: { type: 'number' }, waits: LIST, proof: { type: 'string' }, on_owner_pc: { type: 'boolean' } },
  required: ['id', 'wave', 'title', 'kind', 'lines', 'waits', 'proof', 'on_owner_pc'],
}
const FINAL = {
  type: 'object',
  properties: { file: { type: 'string' }, prs: { type: 'array', items: PR }, waits_on_other_fronts: LIST, github_settings: LIST, exit: { type: 'string' }, left_out: LIST, fixed: LIST, refused: LIST },
  required: ['file', 'prs', 'waits_on_other_fronts', 'github_settings', 'exit', 'left_out', 'fixed', 'refused'],
}

phase('Map')
await agent(`${BRIEF}

Task: write the map of the front in ${MAP}: "How to read", the terms with an example, "In twelve lines", and then:
1. What the design asks of this front, with file:line, and its exit.
2. What main has for it today, with file:line.
3. The code to port, file by file and function by function, with file:line: what it does, what it needs, the cases it protects (a bug that happened, a risk on the PC of a person using the app), and what can leave when it is ported with cuts.
4. What the critique of the design said of this front, when the material has one.
5. Where this front touches the other fronts: names, effects, events, shared files.
6. "Questions for the plan", each with an example.
Read the real code. You may run code of a checkout in a scratch copy when it helps the map.`,
  { label: `map:${args.front}`, phase: 'Map', model: MODEL, effort: 'xhigh' })

phase('Plan')
await agent(`${BRIEF}

The map of the front is in ${MAP}: read it whole, and check in the code what you need.
Task: write the plan of the front in ${PLAN}${args.format ? `, in the format of ${args.format}` : ''}:
1. The top: the owner's order and what it is worth; the terms, with an example; "In twelve lines".
2. "Decisions of the plan": each question of the map, decided, with why.
3. What every PR follows: the request line, the kind, tools/check.py, the proof on a PC when there is one, and the PC left as it was found.
4. The PRs, each in a section that serves alone as the spec of an agent that read only it, the top and what every PR follows: the id, the title, the kind and why its files fit its paths, the files, about how many lines, what is ported (file:line) and what is new, what it waits for, and the proof card: what runs, where, and what counts as PASS. The card fails when the PR is wrong.
5. The waves and who waits for whom, as parallel as the plan allows.
6. The exit of the front, how it runs without the owner, and what counts as PASS.
7. The GitHub settings left, if any, with when.
8. What is out of this front, with why and where it goes.
9. The risks and who holds them.`,
  { label: `plan:${args.front}`, phase: 'Plan', model: MODEL, effort: 'xhigh' })

phase('Refute')
const LENSES = [
  { id: 'code', text: 'Each claim about the code matches file:line; each PR fits its kind path by path; each card runs without the owner and fails when the PR is wrong. A wrong claim about the code is a serious defect.' },
  { id: 'smallest', text: 'A PR or a piece the stage does not ask for; a PR over 400 lines or an estimate that does not hold; a wait missing or too many; the most parallel the plan allows.' },
  { id: 'faithful', text: args.faithful_lens || 'The plan does what the scope asks, and each decision of the context holds.' },
]
const refutations = await parallel(LENSES.map(lens => () => agent(`${BRIEF}

Read the plan in ${PLAN}, the map in ${MAP} and the code you need. You are a refuter: edit nothing. Your lens: ${lens.text}

Answer "NO DEFECT IN THIS LENS" or the list of real defects, each with where, the problem and the exact fix. Personal taste is not a defect. No score.`,
  { label: `refute:${args.front}:${lens.id}`, phase: 'Refute', schema: REFUTED, model: MODEL, effort: 'xhigh' })))

phase('Fix')
const final = await agent(`${BRIEF}

The three refutations of the plan in ${PLAN}:
${JSON.stringify(refutations.filter(Boolean), null, 2)}

Task, one pass: check each defect in the code and in the design. Fix in the plan, and in the map when the error is the map's, what is real, with the smallest change. Refuse the rest, with why, in a section "Refused findings" at the end of the plan. Return the path of the plan; the PRs (id, wave, title, kind, lines, what each waits for, its proof in one line, and whether the proof runs on the owner's PC); what the front waits for from the others; the GitHub settings left; the exit in one line; what is out; what you fixed and what you refused.`,
  { label: `fix:${args.front}`, phase: 'Fix', schema: FINAL, model: MODEL, effort: 'xhigh' })

return { front: args.front, refutations, final }
