# Flagsmith CLI calls made by fcc (for auditing; you do not need to run these)

All calls add `-p <project id> -e <client key> --no-input`. Reads use `--json`.

| Step | Call |
|---|---|
| preflight | `flagsmith auth status` · `flagsmith config --json` · `flagsmith project get <p>` · `flagsmith env get <env> -p <id>` |
| preflight | `flagsmith flag get <flag>` · `flagsmith flag list --feature <flag> --identities` · `flagsmith feature list` (closest names) |
| plan | `flagsmith segment list` (auto canary) · `flagsmith flag get <flag> --identifier <id>` (canary must have no override) |
| apply canary | `flagsmith flag update <flag> --value=<v> --type <string\|integer\|boolean> --identifier <id> --yes` (or `--segment <name>`) |
| verify | `flagsmith flag get <flag> [--identifier <id>]` (Admin read-back, typed) · `flagsmith eval <flag> [--identity <id>]` (what SDKs see) |
| apply rollout | `flagsmith flag update <flag> --value=<v> --type <t> --yes` · `flagsmith flag delete <flag> --identifier <id> --yes` |
| record | `flagsmith api "api/v1/audit/?project=<id>&environments=<env id>&page_size=3"` (best effort; may be plan-gated) |
| rollback | `flagsmith flag update <flag> --value=<old> --type <old type> --yes` · `flagsmith flag delete <flag> --identifier <id> --yes` |

Typing rules that make this skill necessary: `--type` accepts only string, integer and boolean. JSON and decimals are stored as strings and never validated. Without `--type`, the string "10" becomes the integer 10. Writes without a terminal need `--yes`; there is no dry run.
