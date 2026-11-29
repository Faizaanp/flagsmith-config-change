# Try the skill on self-hosted open-source Flagsmith

Tested with open-source Flagsmith **2.295.2** in Docker (this folder). The skill and `fcc.py` need no changes: the Flagsmith CLI reads `FLAGSMITH_API_URL`, and the agent's key is host-scoped (`FLAGSMITH_API_KEY_localhost_8000`).

```sh
sh selfhosted/bootstrap.sh          # starts Postgres + Flagsmith, creates an admin, an org and a Master API key named agent-config-change
export FLAGSMITH_API_URL=...        # paste the export line it prints
sh scripts/seed.sh                  # same sandbox as on Cloud: project skill-sandbox, 10 flags, 2 segments
flagsmith eval support_bot_config --identity qa-lead --persist   # make the canary identity exist
(cd demo/app && npm start)          # the demo app follows FLAGSMITH_API_URL too
```
Then use the skill exactly as on Cloud. A recorded run is in [../demo/replay/selfhosted-run.txt](../demo/replay/selfhosted-run.txt).

Differences we saw on self-hosted: no Edge API, so `eval` hits the same host (instant); the global audit endpoint `api/v1/audit/` returned a server error on this version, so `fcc` reads the project audit endpoint instead; the audit log had no entries in this local setup. Local use only: the compose file's secrets are placeholders.
