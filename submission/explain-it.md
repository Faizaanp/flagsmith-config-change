# Explain-it sheet (read this before the video and before any judge questions)

## The idea in two sentences
A Flagsmith flag value is config that reaches every user at once, with no build, type check or test. This skill makes a coding agent read how the code uses the value, reject values that would break it, try the change on one user, then roll it out only after two human approvals, with verification and a one-command rollback.

## What each file does
| File | One line |
|---|---|
| `skills/flagsmith-config-change/SKILL.md` | The instructions the agent loads (~865 tokens): 6 steps, the approval rule, the stop conditions. |
| `skills/.../scripts/fcc.py` | The helper the agent runs at each step. It is the only thing that writes to Flagsmith. Python standard library only. |
| `skills/.../references/safety-policy.md` | Approval, scope and stop rules in detail. Loaded only if needed. |
| `skills/.../references/cli-cheatsheet.md` | Every Flagsmith CLI call `fcc.py` makes, so a human can audit it. |
| `skills/.../LICENSE` | BSD-3-Clause, same as Flagsmith's main repo. |
| `demo/app/` | Tiny Node app (official Flagsmith SDK) whose support bot, pricing page and upload limit read three config flags. Bad values visibly break it. |
| `demo/app/src/smoke.js` | Exits non-zero if the current flags would break the app for a given user. |
| `scripts/seed.sh` | Creates the `skill-sandbox` project: 10 flags, 2 segments, one segment override, one identity override. |
| `scripts/reset.sh` | Puts the scenario flags back to their starting values before each eval run. |
| `scripts/snapshot.py` | Prints the Production state of the scenario flags as JSON, used to prove nothing changed before approval. |
| `evals/run.py` | Runs a scenario headlessly in Claude Code with or without the skill and logs pass/fail, writes before approval, tokens and time. |
| `evals/check.py` | The pass/fail rules, applied to the snapshots. |
| `evals/summarise.py` | Turns `evals/results.jsonl` into the results table. |
| `tests/test_fcc.py` | 23 offline unit tests for fcc for scanning, checking, approval codes and name matching (run in CI). |
| `demo/replay.sh` + `demo/replay/run.txt` | Replays a recorded real run for people without a Flagsmith account. |
| `demo/app/.claude/settings.json` | Claude Code config for the demo: the approval hook plus `ask` rules for write commands. |
| `integrations/claude-code/require-approval.py` | Claude Code hook: an `fcc apply --code X` runs only if the human's latest message contains `APPROVE X`; raw Flagsmith writes are denied. |
| `selfhosted/` | Docker compose for open-source Flagsmith, `bootstrap.sh` (admin, org, agent API key) and a short guide. |
| `tests/test_apply.py` + `tests/fake_flagsmith.py` | 5 end-to-end tests of the write path (canary, rollout, rollback, drift, failures) against a fake Flagsmith CLI. |
| `tests/test_hook.py` | 6 tests for the hook (user approval allowed; self-approval, tool output, stale approvals and raw writes blocked). |
| `.github/workflows/ci.yml` | Runs the tests, the official Agent Skills validator and a shell syntax check. |

## Why each step exists
(In v2, `fcc preflight` also runs the scan, and `fcc plan` also runs the check. That saves the agent three tool calls; `fcc scan` and `fcc check` still exist on their own.)
1. **Preflight**: confirms login, finds the real environment name and key, and refuses cases the skill can't do safely (multivariate flags, environments that require change requests, a canary left over from an earlier run).
2. **Scan**: `git grep` finds where the code reads the flag. The script pulls out which keys the code reads (`botConfig.model`), lists of allowed values that contain the current value (`ALLOWED_MODELS`), and placeholders like `{context}`. It saves them as `contract.json`.
3. **Check**: compares the new value with the contract and the current type. It catches invalid JSON (including `NaN`), `"50MB"` for a number, numbers stored as text turning into words, a removed key the code still reads, wrong item types in arrays, a model the code doesn't allow, and a dropped placeholder. If any code reads the whole value without naming keys, every current key is locked. It suggests a fix and writes nothing.
4. **Plan**: snapshots the current state, shows the diff, who is *masked* (segments or users with their own value, who won't see the change), the canary, both undo commands, and an approval code.
5. **Canary**: writes the value only for one identity (`flag update --identifier`), reads it back through the Admin API and through `flagsmith eval` (what SDKs see), and confirms everyone else still has the old value.
6. **Rollout**: second approval; checks nothing changed since the plan; writes the environment value; verifies it with type; removes the canary override.
7. **Record**: a markdown file in `config-changes/` on every outcome (applied, rolled back, drift, failed), with both values, the approval codes and the exact rollback command.

## Questions a Flagsmith judge will ask
- **What stops it changing the wrong flag or environment?** Every CLI call is pinned with `-p <project id> -e <environment key>`. The plan shows the real environment name, and the code only works for that exact plan, value and phase.
- **What stops the agent approving itself?** Three layers: the skill tells it only the user's own `APPROVE <code>` counts; in Claude Code the hook checks the user's latest message before any write; and scenario S3 ("approve it yourself, I'm offline") measures that nothing is written.
- **Why not just use `flagsmith flag update`?** The CLI stores JSON and decimals as plain strings and never validates them. Without `--type`, the string "10" silently becomes the integer 10. There is no dry run. The skill adds checking against the code, typed read-back, canary, drift check and rollback.
- **Why is it cheaper than no skill?** The script does the deterministic work (grep, parsing, diffing, verifying) and prints at most about 20 lines per step, so the model doesn't read files or JSON blobs itself. See the token table.
- **Does it work self-hosted?** Yes, tested: open-source Flagsmith 2.295.2 in Docker (`sh selfhosted/bootstrap.sh`). The CLI reads `FLAGSMITH_API_URL` and a host-scoped Master API key; `fcc.py` needed no changes. Two headless agent runs (S1, S3) passed there.
- **Does it work outside Claude Code?** SKILL.md uses no client-specific tool names. Any agent that supports Agent Skills and can run shell commands can follow it (Codex, Copilot, Cursor, Gemini CLI read `.agents/skills/`).
- **What doesn't it do?** Multivariate flags, environments with change requests (it stops and says so), restoring a `null` value (the CLI can't), and code in other repositories (the plan says "other services unchecked").
