import json
import subprocess
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parent.parent / ".claude" / "workflows"
COMPILE = """
const AsyncFunction = (async () => {}).constructor
for (const file of process.argv.slice(1)) {
  const body = require('fs').readFileSync(file, 'utf8')
  new AsyncFunction(body.replace('export const meta', 'const meta'))
}
"""
ROUND_WITH_A_SILENT_AUTHOR = """
const AsyncFunction = (async () => {}).constructor
const body = require('fs').readFileSync(process.argv[1], 'utf8')
const reviewed = { in_dir: true, head: 'a'.repeat(40), findings: [], patterns: [] }
const agent = async (_, { agentType }) => agentType === 'reviewer' ? reviewed : null
new AsyncFunction('args', 'agent', 'phase', body.replace('export const meta', 'const meta'))({ n: 2, pr: 7 }, agent, () => {})
  .then(round => console.log(JSON.stringify(round)), error => console.log(error.message))
"""
RUN = """
const AsyncFunction = (async () => {}).constructor
const body = require('fs').readFileSync(process.argv[1], 'utf8')
const run = new AsyncFunction('args', 'phase', 'agent', 'parallel', body.replace('export const meta', 'const meta'))
const agent = async (_, options) => console.log(options.label)
run(process.argv[2] && JSON.parse(process.argv[2]), () => {}, agent, async () => []).catch(error => console.log(error.message))
"""


def compiled(files: list[Path]) -> subprocess.CompletedProcess[str]:
    node = ["node", "-e", COMPILE, *map(str, files)]
    return subprocess.run(node, capture_output=True, encoding="utf-8")


@pytest.mark.timeout(5)
def test_each_workflow_compiles_as_the_body_of_an_async_function() -> None:
    files = sorted(WORKFLOWS.glob("*.js"))
    assert files
    result = compiled(files)
    assert result.returncode == 0, result.stderr


@pytest.mark.timeout(5)
def test_a_workflow_one_brace_short_fails(tmp_path: Path) -> None:
    broken = tmp_path / "broken.js"
    broken.write_text("export const meta = {}\nif (args) {\n  log(1)\n", "utf-8")
    result = compiled([broken])
    assert result.returncode == 1


@pytest.mark.timeout(5)
def test_a_round_whose_author_returns_nothing_stops_with_its_number() -> None:
    node = ["node", "-e", ROUND_WITH_A_SILENT_AUTHOR, str(WORKFLOWS / "pr-round.js")]
    result = subprocess.run(node, capture_output=True, encoding="utf-8")
    assert result.stdout == "review round 2 of #7: the author returned nothing\n"


@pytest.mark.timeout(5)
def test_stage_plan_with_an_empty_or_missing_argument_stops_before_any_agent() -> None:
    node = ["node", "-e", RUN, str(WORKFLOWS / "stage-plan.js")]
    runs = [[*node, json.dumps({"front": ""})], node]
    said = [
        subprocess.run(each, capture_output=True, encoding="utf-8").stdout
        for each in runs
    ]
    assert said == ["stage-plan: args lacks front, title, scope, out\n"] * 2


@pytest.mark.timeout(5)
def test_stage_plan_with_its_four_arguments_runs_its_first_agent() -> None:
    args = json.dumps({"front": "f", "title": "t", "scope": "s", "out": "o"})
    node = ["node", "-e", RUN, str(WORKFLOWS / "stage-plan.js"), args]
    result = subprocess.run(node, capture_output=True, encoding="utf-8")
    assert result.stdout.splitlines()[0] == "map:f"


@pytest.mark.timeout(5)
def test_only_a_passed_gate_requests_a_codex_review() -> None:
    script = """
const body = require('fs').readFileSync(process.argv[1], 'utf8')
const run = new (async () => {}).constructor('args', 'agent', 'phase', 'log',
    body.replace('export const meta', 'const meta'))
const args = { pr: 7, spec: 'plan', model: 'old', effort: 'low' }
const gate = { head: 'abc1234', body: 'text', reasons: [], changes_a_check: [], combined: [] }
async function review(ok) {
  const agent = async (_, options) => {
    if (options.phase !== 'Gate') throw Error(options.phase)
    return { ...gate, ok }
  }
  return (await run(args, agent, () => {}, () => {})).review
}
Promise.all([review(false), review(true)]).then(out => console.log(JSON.stringify(out)))
"""
    node = ["node", "-e", script, str(WORKFLOWS / "final-review.js")]
    result = subprocess.run(node, capture_output=True, encoding="utf-8", check=True)
    stopped, review = json.loads(result.stdout)
    assert stopped is None
    assert review["role"] == "review"
    assert review["target"] == {
        "providerInstanceId": "codex",
        "model": "gpt-6.3-astra",
        "options": {"reasoningEffort": "xhigh"},
    }
    reviewer = WORKFLOWS.parent / "agents" / "final-reviewer.md"
    assert reviewer.is_file()
    assert reviewer.relative_to(WORKFLOWS.parents[1]).as_posix() in review["task"]
    assert "head abc1234" in review["task"] and "enqueue: false" in review["task"]
