# A new machine

What a new machine needs to run the process of `docs/process.md`, and how a stage resumes on it.

## What to install

By role. Each role needs what the role above it needs.

| Role | Needs | For |
|---|---|---|
| contributor | git (on Windows, Git for Windows, which brings the Git Bash that Claude Code and the proof cards use); on Windows, the C++ build tools that `docs/CONTRIBUTING.md` names; uv 0.12.15; gh, logged in; Node 20 or newer, with npm; Claude Code 2.1.332 or newer (the version that runs the workflows of .claude/workflows/ by name), with login | the Check, the findings, the workflows: `tools/workflows_test.py` runs Node, and the ui step of the Check runs npm |
| maintainer | T3 Code with Claude and Codex signed in, with GPT‑6.3 Astra at xhigh effort in Codex; gh with the scope `workflow` | the final review and the merge queue; the merge of a PR that changes `.github/workflows/` |
| owner | T3 Code, with its Claude and Codex providers, for Opus and GPT Astra; on Windows, an administrator account | the council of a stage plan; the proofs on the machine |

Check each version against the table:

```sh
git --version
bash --version
uv --version
gh --version
node --version
npm --version
claude --version
```

## What to configure

1. `claude`, logged in with a plan that has Opus 5.6.
2. `gh auth login`, then `gh auth refresh -s workflow`.
3. The name and e-mail of git: `git config --global user.name` and `git config --global user.email`.
4. For the final review, check in T3 Code that Codex offers `gpt-6.3-astra` with `reasoningEffort` set to
   `xhigh`.

## What to bring back

```sh
git clone -c core.longpaths=true https://github.com/ritmelli/ritmelli.git
cd ritmelli
uv sync --locked
uv run python tools/check.py
```

On Windows, before the last command, run the two builds that `docs/CONTRIBUTING.md` gives: some tests load their DLLs.

On Windows, a worktree of the clone in a deep folder, such as the scratch folder of a review, holds files whose path
passes 260 characters, and git writes them only with `core.longpaths` on. Elsewhere the setting does nothing.

Then open Claude Code in the clone once, interactively, and accept its trust dialog: until then, it ignores the
permissions of `.claude/settings.json`. Keep one session in charge of the stage. For the council and the final
reviews, use the T3 Code project on the clone with the plan folder among its extra folders.

## Resume a stage

Open the T3 Code project on the clone, add the plan folder and ask it to resume stage `<n>` from the plan
at `<path>`. The `stage` skill, in `.claude/skills/stage/SKILL.md`, reads GitHub and runs the workflow each PR needs.

## What does not come back

- The journal of a workflow that was running. Its PR resumes from its body.
- The scratch folders.
- A plan that lived only on the old machine. Plans stay on the machine of the person who develops, as
  `docs/process.md` says. GitHub still shows what each PR did.
