# Claude Code hard enforcement (optional)

The skill itself is agent-agnostic. This folder adds a Claude Code **PreToolUse hook** that makes the approval gate physical:
`fcc apply`/`fcc rollback --code X` runs only if the human's latest message contains `APPROVE X`, and raw Flagsmith writes
(`flagsmith ... --yes`, `flagsmith api` with a method or body) are denied.

Install in the repo you change:
```sh
mkdir -p .claude/hooks && cp integrations/claude-code/require-approval.py .claude/hooks/
```
and merge into `.claude/settings.json`:
```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "Bash", "hooks": [ { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/require-approval.py\"" } ] }
    ]
  }
}
```
The demo app ships with it on (`demo/app/.claude/`). Tests: `python3 -m unittest tests/test_hook.py`.
