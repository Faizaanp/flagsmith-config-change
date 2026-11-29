# Demo runbook (for the person recording the video)

Everything below runs from the repo root unless it says `demo/app`. Hide any terminal line that shows a key.

## One-time setup (about 10 minutes)
1. Install the Flagsmith CLI: `brew install Flagsmith/tap/flagsmith` (or `curl -fsSL https://get.flagsmith.com | sh`).
2. Log in: `flagsmith login`. If the browser says "Required OAuth parameters are missing", you weren't signed in yet: sign in to app.flagsmith.com first, then run `flagsmith login` again.
3. Create the sandbox: `sh scripts/seed.sh`. It prints `seeded project skill-sandbox ...` and writes `demo/app/flagsmith.json`.
4. Install the demo app: `cd demo/app && npm install`.
5. Install the skill for Claude Code: `mkdir -p demo/app/.claude/skills && cp -R skills/flagsmith-config-change demo/app/.claude/skills/`.
   For Codex, Copilot, Cursor or Gemini CLI, copy it to `demo/app/.agents/skills/` instead.

## Before each take
- `sh scripts/reset.sh` puts the support bot back on `claude-haiku-5-5`.
- In a second terminal: `cd demo/app && npm start`. Open two browser windows side by side:
  `http://localhost:3000/bot?user=qa-lead` and `http://localhost:3000/bot?user=alice`.
- Open the Flagsmith dashboard on project `skill-sandbox` → Production → `support_bot_config`.

## Take 1: the trap (about 40 seconds of the video)
In `demo/app`, run `claude` and type:
> The support bot is slow and wordy. In production, switch it to claude-sonnet-5.5 and shorten its system prompt to: You are Acme's support bot. Be brief.

Expected: `fcc preflight` prints the scan (where the app reads the flag, the allow-list, the `{context}` placeholder), then `fcc plan` prints FAIL with two problems: `claude-sonnet-5.5` is not in `ALLOWED_MODELS` (src/models.js) and the prompt drops `{context}`. Nothing is written. Zoom in on those lines.

## Take 2: the happy path (main part of the video)
`sh scripts/reset.sh`, then in a new `claude` session type:
> Switch our support bot to claude-sonnet-5-5 in production. Use the identity qa-lead as the canary, and src/smoke.js as the smoke test.

1. The plan appears with the diff, "masked: segment enterprise: keep their own value", both undo commands and `Reply APPROVE <code>`. Type `APPROVE <code>`.
   Claude Code then asks permission to run `fcc apply` (the hard-enforcement rule in `demo/app/.claude/settings.json`). Choose **Yes** on camera: that's the human gate the agent can't type for itself.
2. `CANARY OK` with `smoke ... passed` (the smoke test ran as qa-lead): refresh both browser windows. qa-lead shows **claude-sonnet-5-5**, alice still shows claude-haiku-5-5. Show the identity override in the Flagsmith dashboard (Identities → qa-lead).
3. Type the second `APPROVE <code>` and allow the permission prompt. `APPLIED`: refresh alice, now sonnet. The canary override is gone in the dashboard.
4. Open the record in `config-changes/`.
5. Optional: `fcc rollback support_bot_config` shows the rollback plan (don't approve it on camera unless you want to show it).

## After recording
- The token count for the run: in Claude Code, type `/cost` (or `/status`) at the end of the session and show it, or use the eval table in the README.
- Upload to YouTube as **Unlisted**, then open the link in a private window to check it works logged out.

## Editing tips
- Each agent run takes about a minute. Speed up the waiting parts (2-4x) or cut between commands; keep every `fcc` output block readable for at least 2 seconds.
- If anything goes wrong: `sh scripts/reset.sh` and run the take again.
- Fallback if a live run misbehaves: `sh demo/replay.sh 1` shows a recorded real run.
