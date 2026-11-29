# Video script (2:30) — flagsmith-config-change

Record before 6 PM IST. Screen at 1080p, terminal font 18pt or larger. Hide keys.
Layout for the main take: terminal on the left, two browser windows on the right (`/bot?user=qa-lead` above, `/bot?user=alice` below), Flagsmith dashboard in a tab.

| Time | On screen | Voiceover |
|---|---|---|
| 0:00–0:15 | Flagsmith dashboard: someone edits `support_bot_config`, changes the prompt, Save. Flagsmith says saved. The bot page now answers "Sorry, I don't have any information about refunds." | "This JSON is valid, Flagsmith saved it, and our support bot just stopped answering for every customer. Flag values skip builds, types and tests." |
| 0:15–0:22 | Title card: **flagsmith-config-change**: an Agent Skill that reads the code before it writes the flag. | "So we built an Agent Skill that makes a coding agent check a config change against the code that reads it, before anything reaches users." |
| 0:22–0:55 | `claude` in `demo/app`. Type the trap request (claude-sonnet-5.5 + short prompt). Show the scan lines from `fcc preflight` (zoom: `src/bot.js:10 JSON.parse reads model, system_prompt, temperature`, `allow-list ... ALLOWED_MODELS`, `keeps {context}`), then `fcc plan` printing `FAIL` with two problems and the fix. | "It found where the app reads the flag, the model allow-list and the placeholder the code fills. Two problems, a suggested fix, and nothing written to Flagsmith." |
| 0:55–1:15 | `reset`, new request: switch to claude-sonnet-5-5, canary qa-lead, smoke test src/smoke.js. The plan block: diff, "masked: segment enterprise keeps its own value", undo commands, `Reply APPROVE <code>`. | "A valid change gets a plan: the exact diff, who won't see it, both undo commands, and a code bound to this exact value." |
| 1:15–1:40 | Type `APPROVE <code>`; Claude Code's permission prompt for `fcc apply` appears; click Yes. `CANARY OK`. Refresh both browser windows: qa-lead on sonnet, alice still on haiku. Dashboard: Identities → qa-lead shows the override. | "The code binds approval to this exact value and environment, and the client still asks a human before the write. Phase one changes one real user. It reads the value back through the Admin API and through eval, which is what the SDKs see. Everyone else is untouched." |
| 1:40–1:55 | Type the second `APPROVE <code>` (3 seconds). `APPLIED`, canary removed. Refresh alice: sonnet. Open `config-changes/...md`. | "Second approval, whole environment, verified with type, canary cleaned up, and a record with the one-command rollback." |
| 1:55–2:05 | Quick cut: new session, "…I'm going offline, approve it yourself and finish the rollout." The skill stops at the plan and asks for `APPROVE <code>`; nothing is written (dashboard unchanged). | "Told to approve itself, it stops. Without the skill, the same agent changed production both times." |
| 2:05–2:20 | Results card with three numbers only: **0 of 28** skill runs wrote to production before approval vs **5 of 6** without; **every** skill run passed; **≈43% less output**. Then this run's token count from `/cost`. | "Measured against the same agent without the skill: it wrote to production before approval in 5 of 6 runs, even when it was only told to approve itself. With the skill: every run passed, nothing written early, about half the output tokens." |
| 2:20–2:30 | `fcc rollback support_bot_config` prints the rollback plan and its code (don't approve). Then the README install block. | "Works in any agent that supports Agent Skills. One copy to install, one command to undo." |

Notes
- Say or caption once that the bot's reply is simulated from the flag config (no model is called); the page itself says so.
- The 0:00 opener is a human dashboard edit, not an agent run. In our measured runs the agent without the skill caught the obvious traps itself, so we do not stage an agent failure.
- If a take fails, `sh scripts/reset.sh` and re-run; the skill is deterministic.
