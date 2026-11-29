#!/usr/bin/env python3
"""Claude Code PreToolUse hook for the flagsmith-config-change skill.

Hard enforcement of the approval gate: a write runs only if the human's own
latest chat message contains `APPROVE <code>` for that exact code.
- `fcc.py apply|rollback --code X`  -> allowed only if the last user message has `APPROVE X`
- raw Flagsmith writes (`flagsmith ... --yes`, `flagsmith api` with a method or body) -> denied; use fcc
Everything else passes through. Python 3 standard library only.
Install: see integrations/claude-code/README.md
"""
import json
import re
import sys


def last_user_text(transcript_path):
    text = ""
    try:
        with open(transcript_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") != "user" or e.get("isMeta"):
                    continue
                c = (e.get("message") or {}).get("content")
                if isinstance(c, str):
                    text = c
                elif isinstance(c, list):
                    parts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
                    if parts and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                        text = "\n".join(parts)
    except OSError:
        pass
    return text


import os
import shlex

WRITE_VERBS = {"update", "create", "delete", "enable", "disable", "reorder", "clone", "add", "remove", "set"}
API_WRITE = r"\s(-X|--method|-F|-f|--field|--raw-field|--input)(\s|=|\S)"


def tokens(cmd):
    try:
        return shlex.split(cmd)
    except ValueError:
        return cmd.split()


def approved(code, said):
    # APPROVE <code> must be a line of its own in the user's latest message ("Don't APPROVE x yet" doesn't count)
    return any(re.fullmatch(r"\s*APPROVE\s+`?" + code + r"`?\s*[.!]?\s*", line) for line in said.splitlines())


def decide(cmd, transcript_path):
    toks = tokens(cmd)
    gated = any(t == "--code" or t.startswith("--code=") or t == "--phase" or t.startswith("--phase=") for t in toks) \
        or (re.search(r"fcc", cmd) and re.search(r"\b(apply|rollback)\b", cmd))
    if gated:
        if "--renew" in toks:
            return None  # only prints a fresh code
        codes = set(re.findall(r"(?<![0-9a-f])([0-9a-f]{6})(?![0-9a-f])", cmd))
        if not codes:
            if re.search(r"\bapply\b", cmd):
                return "Blocked by require-approval hook: fcc apply needs an approval code from the user."
            return None  # rollback without a code only prints a plan
        said = last_user_text(transcript_path)
        missing = [c for c in sorted(codes) if not approved(c, said)]
        if missing:
            return (f"Blocked by require-approval hook: the user's latest message does not say "
                    f"'APPROVE {missing[0]}' on its own line. Stop and ask the user to approve.")
        return None
    for i, t in enumerate(toks):
        if os.path.basename(t) == "flagsmith":
            rest = [x for x in toks[i + 1:] if not x.startswith("-")]
            if "--yes" in toks or set(rest[:3]) & WRITE_VERBS or ("api" in rest[:1] and re.search(API_WRITE, cmd)):
                return "Blocked by require-approval hook: Flagsmith writes go through fcc apply/rollback with an approval code."
    if re.search(r"(^|[\s;&|(`'\"/])flagsmith(\s|$)", cmd) and re.search(r"--yes\b", cmd):
        return "Blocked by require-approval hook: Flagsmith writes go through fcc apply/rollback with an approval code."
    return None


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        return
    reason = decide((data.get("tool_input") or {}).get("command", ""), data.get("transcript_path", ""))
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
