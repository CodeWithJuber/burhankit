# Integrations

![Ways to use Burhan through chat instructions, the local CLI, the Claude Code plugin, and Git or CI checks.](../assets/diagrams/07-host-integrations.webp)

## Claude Code

![The Claude Code plugin has seven skills, five agent roles, and three lifecycle hooks that invoke the local CLI.](../assets/diagrams/14-claude-code-plugin-architecture.webp)

```
/plugin marketplace add CodeWithJuber/burhankit
/plugin install burhan@burhankit
```

To try a checkout without installing: `claude --plugin-dir ./burhankit`.

| Piece | What it does |
| --- | --- |
| Skill `research` | Loaded by the agent whenever research or reporting results is in play. Holds the rules and the loop |
| `/burhan:start`, `gate`, `test`, `claim`, `verify`, `status` | One command per stage |
| Agents `verifier`, `critic`, `librarian`, `generator`, `lens-reader` | Separate contexts for judging, searching and generating |
| Hook `SessionStart` | Tells the agent the state of the run in this folder |
| Hook `PreToolUse` | Blocks reading sealed data before the frozen evaluation, editing frozen files, and writing run state by hand |
| Hook `Stop` | Blocks ending a turn while `claim.md` is above draft and fails `burhan check` |

The hooks need `python3` on the path. They do nothing in a folder that holds no run.

## Other agents

Any agent that reads `AGENTS.md` gets the rules from the file `burhan init` writes. Install the
CLI (`pipx install git+https://github.com/CodeWithJuber/burhankit`) so the agent can call it.
The agent prompts in `agents/` are plain Markdown and can be pasted into any system that
supports sub-agents or roles.

Without hooks, nothing blocks an early look at sealed data. `burhan check` still catches a
changed sealed file, a changed frozen file, and every claim-level problem.

## Git

```bash
cp hooks/git/pre-commit .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit
```

## Continuous integration

```yaml
- run: pip install git+https://github.com/CodeWithJuber/burhankit
- run: burhan check
  working-directory: path/to/run
```
