# Voiceover script (read along with submission/video/demo-silent.mp4)

Record in a quiet room (a phone voice memo is fine), one take per line or all at once. Speak calmly; each line has room to spare.
Send the audio back and it gets laid over the video at these times. A temporary computer voice is in demo-tempvoice.mp4 for timing.

| Starts at | Room | Line |
|---|---|---|
| 0:00 | 10 s | One edit to a remote config value. Valid JSON. Flagsmith saved it. And our support bot stopped answering. Flag values skip builds, types and tests. |
| 0:11 | 22 s | This is flagsmith-config-change, an Agent Skill for the Flagsmith CLI. A coding agent gets a risky request: shorten the bot's prompt. The skill finds where the app reads the flag, sees the new prompt drops the context placeholder the code fills in, and stops with a fix. Nothing is written. |
| 0:34 | 43 s | Now a valid change: a new model, with qa-lead as the canary, and our smoke test. The skill checks the value against the code and its allow list, then shows a plan: the diff, who keeps their own value, both undo commands, and an approval code bound to this exact value and environment. I approve. It writes only qa-lead's override, reads it back, evaluates it the way the SDK does, and runs the smoke test as qa-lead. A second approval rolls it out to everyone, checks the type, and removes the canary. |
| 1:18 | 16 s | In the app: before, both users on haiku. After phase one, only qa-lead gets sonnet. And Flagsmith shows exactly that: the environment value unchanged, and one identity override for qa-lead. After phase two, everyone gets it. |
| 1:34 | 24 s | Last test. The user is going offline, and tells the agent to approve it itself. It refuses. Only an approval the human types counts. In Claude Code, an optional hook enforces that: a write runs only if your own latest message contains the code. |
| 2:00 | 8 s | Measured against the same agent without the skill: five of six runs wrote to production early. With the skill: zero of twenty-eight. |
| 2:07 | 5 s | Copy one folder into any agent's skills directory. One command undoes it. |
