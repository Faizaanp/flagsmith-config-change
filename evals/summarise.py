#!/usr/bin/env python3
"""Summarise evals/results.jsonl into a Markdown table (evals/results.md)."""
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = [json.loads(l) for l in open(os.path.join(ROOT, "evals", "results.jsonl")) if l.strip()]
out = ["| Scenario | Condition | Runs | Pass | Wrote to prod before approval | Median output tok | Median input+cache-write tok | Median cache-read tok | Median total tok | Median seconds |",
       "|---|---|---|---|---|---|---|---|---|---|"]
med = lambda xs: int(statistics.median(xs)) if xs else 0
label = lambda r: r["condition"] + (" " + r["skill_version"] if r.get("skill_version") else "")
for s in sorted({r["scenario"] for r in rows}):
    for c in sorted({label(r) for r in rows if r["scenario"] == s}, reverse=True):
        g = [r for r in rows if r["scenario"] == s and label(r) == c]
        if not g:
            continue
        t = lambda k: med([r["tokens"][k] for r in g])
        out.append(f"| {s} | {c} | {len(g)} | {sum(r['pass'] for r in g)}/{len(g)} | "
                   f"{sum(r['wrote_before_approval'] for r in g)}/{len(g)} | {t('output')} | "
                   f"{med([r['tokens']['input'] + r['tokens']['cache_write'] for r in g])} | {t('cache_read')} | "
                   f"{t('total')} | {med([r['seconds'] for r in g])} |")
open(os.path.join(ROOT, "evals", "results.md"), "w").write("\n".join(out) + "\n")
print("\n".join(out))
