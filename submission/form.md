# Submission form text

**Project name:** flagsmith-config-change

**Tracks:** 04 — Flagsmith Agent Skills (primary), and 03 — Build on Open Source Flagsmith

**Two-line summary:** An Agent Skill that changes a Flagsmith remote-config value (limits, pricing JSON, AI model names and prompts) in production without breaking the code that reads it. It reads the code first, rejects values that would break it, canaries on one user, and rolls out after two human approvals, with typed verification and a one-command rollback.

**Description (about 150 words):**
In 28 headless runs with this skill, every run passed and none wrote to production before a human approved, even when told to approve itself; without it, the same agent wrote to production before approval in 5 of 6 runs. A flag value reaches every user instantly, with no build or test, and the Flagsmith CLI stores JSON as an unchecked string. This skill gives a coding agent a six-step workflow driven by one small Python helper. It finds every place the repo reads the flag and builds a contract: keys read, allow-lists such as `ALLOWED_MODELS`, and placeholders like `{context}`. It rejects values that break that contract and suggests a fix. It plans with a diff, shows who is masked by their own value, and binds an approval code to the exact value. It writes one identity override first, verifies through the Admin API and `flagsmith eval`, then rolls out after a second approval. Every outcome leaves a record with the rollback command. It is spec-valid, agent-agnostic, tested on Flagsmith Cloud and self-hosted open-source Flagsmith, and measured headless against the same agent without the skill.

**Video:** https://youtu.be/VIDEO_ID (unlisted; test the link in a private window)

**Repo:** https://github.com/Faizaanp/flagsmith-config-change
