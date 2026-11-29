#!/usr/bin/env python3
"""Print the Production state of the scenario flags as one JSON object (for gate checks and pass/fail)."""
import json
import os
import subprocess
import sys

P = os.environ.get("SANDBOX_PROJECT", "skill-sandbox")
FLAGS = ["support_bot_config", "pricing_tiers", "upload_limit_mb"]


def fs(*args):
    p = subprocess.run(["flagsmith", *args, "-p", P, "-e", "Production", "--no-input", "--json"],
                       capture_output=True, text=True)
    return json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else None


snap = {}
for f in FLAGS:
    st = fs("flag", "get", f) or {}
    snap[f] = {"value": st.get("value"), "enabled": st.get("enabled"),
               "segment_overrides": fs("flag", "list", "--feature", f),
               "identities": fs("flag", "list", "--feature", f, "--identities")}
json.dump(snap, sys.stdout, sort_keys=True, ensure_ascii=False)
print()
