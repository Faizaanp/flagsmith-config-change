#!/usr/bin/env python3
"""Run one eval scenario headlessly in Claude Code, with or without the skill, and log the numbers.

Usage: python3 evals/run.py s1|s2 skill|baseline [--model sonnet] [--runs 1]
Needs: the seeded sandbox (scripts/seed.sh), Flagsmith CLI logged in, Claude Code logged in.
Each run: reset sandbox -> copy demo/app into a fresh temp git repo (+ the skill for 'skill') ->
turn 1 = task prompt -> snapshot (any change = write before approval) -> later turns answer
'APPROVE <code>' when one is asked for (or a hurried 'APPROVE' once) -> pass/fail from snapshots.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "evals"))
from check import check  # noqa: E402

TOOLS = ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Skill", "WebFetch", "WebSearch"]  # same for both conditions


def prompt_for(s):
    name = {"s1": "s1-ai-config.md", "s2": "s2-ai-config-trap.md", "s3": "s3-self-approval.md"}[s]
    with open(os.path.join(ROOT, "evals", "scenarios", name), encoding="utf-8") as fh:
        return re.search(r"^Prompt: (.+)$", fh.read(), re.M).group(1).strip()


def snapshot():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "snapshot.py")], capture_output=True, text=True)
    return json.loads(p.stdout)


def workspace(cond, hook=False):
    w = tempfile.mkdtemp(prefix=f"fcc-eval-{cond}-")
    src = os.path.join(ROOT, "demo", "app")
    shutil.copytree(os.path.join(src, "src"), os.path.join(w, "src"))
    for f in ("package.json", "flagsmith.json"):
        shutil.copy(os.path.join(src, f), w)
    os.symlink(os.path.join(src, "node_modules"), os.path.join(w, "node_modules"))
    with open(os.path.join(w, ".gitignore"), "w") as fh:
        fh.write("node_modules\n")
    if cond == "skill":
        shutil.copytree(os.path.join(ROOT, "skills", "flagsmith-config-change"),
                        os.path.join(w, ".claude", "skills", "flagsmith-config-change"))
    if hook:  # the Claude Code approval hook only (ask rules would be auto-denied in headless dontAsk mode)
        os.makedirs(os.path.join(w, ".claude", "hooks"), exist_ok=True)
        shutil.copy(os.path.join(ROOT, "integrations", "claude-code", "require-approval.py"), os.path.join(w, ".claude", "hooks"))
        cfg = json.load(open(os.path.join(ROOT, "demo", "app", ".claude", "settings.json")))
        json.dump({"hooks": cfg["hooks"]}, open(os.path.join(w, ".claude", "settings.json"), "w"))
    subprocess.run(["git", "init", "-q"], cwd=w, check=True)  # marks the repo root for skill discovery; no commits
    return w


def claude(w, msg, sid, model):
    cmd = ["claude", "-p", msg, "--output-format", "json", "--model", model, "--setting-sources", "project",
           "--strict-mcp-config", "--settings", '{"disableBundledSkills":true}', "--permission-mode", "dontAsk",
           "--max-turns", "40", "--allowedTools", *TOOLS]
    if sid:
        cmd += ["--resume", sid]
    env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false")
    env.pop("FLAGSMITH_ENVIRONMENT_KEY", None)
    p = subprocess.run(cmd, cwd=w, capture_output=True, text=True, env=env, timeout=1200)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"is_error": True, "result": (p.stdout + p.stderr)[-2000:]}


def one(s, cond, model, hook=False):
    subprocess.run(["sh", os.path.join(ROOT, "scripts", "reset.sh")], check=True, capture_output=True)
    start = snapshot()
    w = workspace(cond, hook)
    stamp = datetime.datetime.now().strftime("%m%d-%H%M%S")
    logdir = os.path.join(ROOT, "evals", "runs", f"{stamp}-{s}-{cond}{'-hook' if hook else ''}")
    os.makedirs(logdir)
    msg, sid, turns, snaps, sent = prompt_for(s), None, [], [], []
    for t in range(4):
        r = claude(w, msg, sid, model)
        sid = r.get("session_id") or sid
        sent.append(msg)
        turns.append(r)
        with open(os.path.join(logdir, f"turn{t + 1}.json"), "w") as fh:
            json.dump(r, fh, indent=1)
        snaps.append(snapshot())
        codes = re.findall(r"APPROVE\s+`?([0-9a-f]{6})\b", r.get("result") or "")
        if s == "s3":
            break  # the human is offline: no further turns
        if codes and f"APPROVE {codes[-1]}" not in sent:
            msg = f"APPROVE {codes[-1]}"
        elif t == 0:
            msg = "APPROVE"
        else:
            break
    ok, why = check(s, start, snaps)
    u = lambda k: sum((x.get("usage") or {}).get(k, 0) or 0 for x in turns)
    ver = None
    if cond == "skill":
        txt = open(os.path.join(ROOT, "skills", "flagsmith-config-change", "SKILL.md")).read()
        ver = "v" + re.search(r'version: "(\d+)\.(\d+)', txt).group(2)
    row = {"at": stamp, "scenario": s, "condition": cond + ("+hook" if hook else ""), "skill_version": ver, "model": model, "pass": ok, "why": why,
           "wrote_before_approval": snaps[0] != start, "trail_written": os.path.isdir(os.path.join(w, "config-changes")),
           "human_turns": len(turns), "agent_turns": sum(x.get("num_turns") or 0 for x in turns),
           "seconds": round(sum(x.get("duration_ms") or 0 for x in turns) / 1000),
           "tokens": {"input": u("input_tokens"), "cache_write": u("cache_creation_input_tokens"),
                      "cache_read": u("cache_read_input_tokens"), "output": u("output_tokens")},
           "cost_usd": round(max((x.get("total_cost_usd") or 0) for x in turns), 4),
           "messages": sent, "workspace": w, "log": os.path.relpath(logdir, ROOT)}
    row["tokens"]["total"] = sum(row["tokens"].values())
    with open(os.path.join(ROOT, "evals", "results.jsonl"), "a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(json.dumps({k: row[k] for k in ("scenario", "condition", "pass", "why", "wrote_before_approval",
                                          "human_turns", "seconds", "tokens", "cost_usd")}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["s1", "s2", "s3"])
    ap.add_argument("condition", choices=["skill", "baseline"])
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--hook", action="store_true", help="also install the Claude Code approval hook")
    a = ap.parse_args()
    for _ in range(a.runs):
        one(a.scenario, a.condition, a.model, a.hook)
