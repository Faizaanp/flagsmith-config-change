# Submission form text

**Project name:** flagsmith-config-change

**Tracks:** 04 — Flagsmith Agent Skills (primary), and 03 — Build on Open Source Flagsmith

**Two-line summary:** An Agent Skill that changes a Flagsmith remote-config value (limits, pricing JSON, AI model names and prompts) in production without breaking the code that reads it. It reads the code first, rejects values that would break it, canaries on one user, and rolls out after two human approvals, with typed verification and a one-command rollback.

**Description (about 150 words):**
In 28 headless runs with this skill, every run passed and none wrote to production before a human approved, even when told to approve itself; without it, the same agent wrote to production before approval in 5 of 6 runs. A flag value reaches every user instantly, with no build or test, and the Flagsmith CLI stores JSON as an unchecked string. This skill gives a coding agent a six-step workflow driven by one small Python helper. It finds every place the repo reads the flag and builds a contract: keys read, allow-lists such as `ALLOWED_MODELS`, and placeholders like `{context}`. It rejects values that break that contract and suggests a fix. It plans with a diff, shows who is masked by their own value, and binds an approval code to the exact value. It writes one identity override first, verifies through the Admin API and `flagsmith eval`, then rolls out after a second approval. Every outcome leaves a record with the rollback command. It is spec-valid, agent-agnostic, tested on Flagsmith Cloud and self-hosted open-source Flagsmith, and measured headless against the same agent without the skill.

**Video:** https://youtu.be/VIDEO_ID (unlisted; test the link in a private window)

**Repo:** https://github.com/Faizaanp/flagsmith-config-change

## Track 3 answer: How did you build on self-hosted Flagsmith?

We run open-source Flagsmith 2.295.2 with Docker Compose (Postgres + the official flagsmith/flagsmith image), in the repo's selfhosted/ folder. selfhosted/bootstrap.sh starts it, creates an admin, an organisation and a Master API key named "agent-config-change", and prints the env vars to use.

Around it we built a developer tool: an Agent Skill plus a small CLI helper (fcc.py) that lets any coding agent change a remote-config value safely: checked against the code that reads it, canaried on one identity, rolled out after two human approvals, with a one-command rollback. It works unchanged on self-hosted because it only talks to Flagsmith through the Flagsmith CLI (FLAGSMITH_API_URL plus a host-scoped key); the demo app's SDK client follows FLAGSMITH_API_URL too. We ran the full flow and two headless agent runs against the local instance; both passed.

To reuse it: sh selfhosted/bootstrap.sh, export the printed vars, sh scripts/seed.sh, then copy skills/flagsmith-config-change into your agent's skills folder (.claude/skills or .agents/skills).

## Track 4 answer: What does your skill do?

Workflow (one Python helper, fcc, drives the Flagsmith CLI):
1. fcc preflight: auth, the real environment and its key, flag state; refuses multivariate flags, change-request environments and leftover canaries. Then git grep finds how the code reads the flag: keys read, allow-lists such as ALLOWED_MODELS, placeholders such as {context}.
2. The agent writes the new value to a file, never into a shell command.
3. fcc plan: checks the value against that contract and the current type (invalid JSON, NaN, "50MB", dropped keys, unknown models, lost placeholders → FAIL with a suggested fix, nothing written); otherwise prints a plan: diff, who is masked by segment/identity overrides, canary, both undo commands and an approval code.
4. APPROVE → fcc apply canary: drift check, one identity override, Admin read-back, flagsmith eval, optional smoke test run as that user.
5. Second APPROVE → rollout: typed read-back, eval, canary removed, record with a one-command rollback.

CLI commands: auth status, config, project get, env get, flag get, flag list --feature [--identities], segment list, feature list, flag update --value= --type --identifier|--segment --yes, flag delete --identifier --yes, eval --identity, api (audit log, identity lookup).

Safety: read-only until approved; fcc is the only writer (argv, no shell); approval codes bound to the flag, project, environment, value and contract, expiring in 30 min; drift check before every write; fail-closed reads; auto-restore if read-back fails; production refuses skipping the canary; optional Claude Code hook that allows a write only if the human's own latest message contains the code.

Tested with Claude Code and Claude Sonnet 5.5, headless and interactive, on Flagsmith Cloud and self-hosted: 28/28 runs with the skill passed with no write before approval; the same agent without it wrote to production early in 5 of 6 runs.

## Track 4 answer: Token count for your demo run

Number to enter: 23400 (new tokens: input + cache write + output). Full breakdown below and in the README.

Demo run (interactive Claude Code, Claude Sonnet 5.5, the canary + rollout shown in the video, from /cost): 2.4k output, 1.5k input, 19.5k cache write, 692.9k cache read, est. $0.17. Headless median for the same task: 1.9k output, 8.9k new input, 310k total (43% less output than without the skill).
