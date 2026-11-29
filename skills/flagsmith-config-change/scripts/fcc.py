#!/usr/bin/env python3
"""fcc: deterministic helper for the flagsmith-config-change Agent Skill.

Subcommands follow the skill's phases:
  preflight <flag>   read-only: context, flag state, blockers
  scan <flag>        read-only: how the repo reads the flag -> contract.json
  check <flag>       offline: validate proposed.txt against the contract
  plan <flag>        read-only: snapshot + plan block + approval code
  apply <flag>       the ONLY writer: canary or rollout, gated by the code
  rollback <flag>    restore the snapshot, gated by its own code

Python 3.8+ standard library only. Every Flagsmith call goes through the
Flagsmith CLI v2 as an argv list (never a shell), pinned to one project and
environment. Output is capped at about 20 lines per command.
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time

STATE = ".flagsmith-change"
RECORDS = "config-changes"
CODE_TTL = 30 * 60
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".next", "vendor", "venv",
             ".venv", "__pycache__", STATE, RECORDS, ".claude", ".agents"}
CODE_EXT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py", ".go", ".rb",
            ".java", ".kt", ".cs", ".php", ".swift", ".rs", ".vue", ".svelte",
            ".scala", ".dart", ".ex", ".exs"}
PROD_WORDS = {"prod", "production", "prd", "live", "release", "main", "master"}
SAFE_WORDS = {"dev", "develop", "development", "test", "testing", "staging", "stage", "stg", "sandbox", "qa",
              "local", "preview", "demo"}
CANARY_WORDS = {"internal", "beta", "staff", "employee", "employees", "qa", "canary", "dogfood", "dogfooding"}


def words(name):
    """Whole words of a name: 'beta-testers' -> {'beta', 'testers'}; 'Qatar users' has no 'qa'."""
    return set(re.findall(r"[a-z0-9]+", (name or "").lower()))


# ---------------------------------------------------------------- utilities
def out(*lines):
    for line in lines:
        print(line)


def stop(word, msg, code=1):
    print(f"{word} {msg}")
    sys.exit(code)


def now():
    return int(time.time())


def hhmm(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%H:%M")


def short(v, n=60):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = s.replace("\n", "\\n")
    return s if len(s) <= n else s[: n - 3] + "..."


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same_target(args, ctx):
    """After preflight, --environment/--project may be repeated but must match the pinned context."""
    env, proj = getattr(args, "environment", None), getattr(args, "project", None)
    if env and env.lower() not in (str(ctx.get("env", "")).lower(), str(ctx.get("env_key", "")).lower()):
        stop("BLOCKED", f"--environment {env} differs from the environment preflight pinned ({ctx.get('env')}); "
                        "re-run preflight")
    if proj and proj.lower() not in (str(ctx.get("project", "")).lower(), str(ctx.get("project_id", "")).lower()):
        stop("BLOCKED", f"--project {proj} differs from the project preflight pinned ({ctx.get('project')})")


def fdir(flag):
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", flag):
        stop("BLOCKED", f"unexpected characters in flag name {flag!r}")
    d = os.path.join(STATE, flag)
    os.makedirs(d, exist_ok=True)
    return d


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def jtype(v):
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return "null"


def fs_type(v):
    """Flagsmith value type of a typed value from `flag get --json`."""
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if v is None:
        return "null"
    return "string"


def as_json_doc(v):
    """Parsed JSON object/array if a string flag value holds one, else None."""
    if isinstance(v, str) and v.strip()[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------- CLI layer
def cli(args, ctx=None, timeout=60):
    cmd = ["flagsmith"] + [str(a) for a in args]
    if ctx:
        cmd += ["-p", str(ctx["project_id"]), "-e", ctx["env_key"]]
    cmd.append("--no-input")
    env = dict(os.environ)
    if ctx:
        # pin SDK reads (eval) to the same environment as Admin writes
        env["FLAGSMITH_ENVIRONMENT_KEY"] = ctx["env_key"]
        env["FLAGSMITH_ENVIRONMENT"] = ctx["env_key"]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
    except FileNotFoundError:
        stop("BLOCKED", "Flagsmith CLI not found. Install: brew install Flagsmith/tap/flagsmith")
    except subprocess.TimeoutExpired:
        stop("FAILED", f"timeout running: {' '.join(cmd[:4])}")


def cli_json(args, ctx=None):
    p = cli(list(args) + ["--json"], ctx)
    if p.returncode != 0:
        return None, p
    try:
        return json.loads(p.stdout), p
    except ValueError:
        return None, p


def err(p):
    lines = [l for l in (p.stderr or p.stdout or "").strip().splitlines() if l.strip()]
    return lines[0][:160] if lines else f"exit {p.returncode}"


def cfg_value(cfg, key):
    v = cfg.get(key) if isinstance(cfg, dict) else None
    if isinstance(v, dict):
        v = v.get("value")
    return v if v not in ("", "-") else None


# ---------------------------------------------------------------- live state
def read_flag(flag, ctx):
    data, p = cli_json(["flag", "get", flag], ctx)
    if data is None:
        return None, p
    ids, p2 = cli_json(["flag", "list", "--feature", flag, "--identities"], ctx)
    segs, p3 = cli_json(["flag", "list", "--feature", flag], ctx)
    if not isinstance(ids, list) or not isinstance(segs, list):
        return None, (p2 if not isinstance(ids, list) else p3)  # fail closed: unknown overrides
    data["_identities"], data["_segments"] = ids, segs
    return data, p


def seg_name(o):
    s = o.get("segment") if isinstance(o, dict) else None
    if isinstance(s, dict):
        return str(s.get("name") or s.get("id"))
    return str(o.get("segment_name") or s or "?") if isinstance(o, dict) else "?"


def ident_name(o):
    if not isinstance(o, dict):
        return "?"
    i = o.get("identity")
    if isinstance(i, dict):
        return str(i.get("identifier") or i.get("id"))
    return str(o.get("identifier") or i or "?")


def fingerprint(st, canary=None):
    """Hash of everything a change could collide with, minus our own canary."""
    kind, target = (canary or ":").split(":", 1) if canary and canary != "none" else ("", "")
    segs = sorted(json.dumps([seg_name(o), o.get("enabled"), o.get("value")], ensure_ascii=False)
                  for o in st.get("_segments") or []
                  if not (kind == "segment" and seg_name(o) == target))
    ids = sorted(json.dumps([ident_name(o), o.get("enabled"), o.get("value")], ensure_ascii=False)
                 for o in st.get("_identities") or []
                 if not (kind == "identity" and ident_name(o) == target))
    core = [st.get("value"), fs_type(st.get("value")), st.get("enabled"), segs, ids]
    return sha(json.dumps(core, ensure_ascii=False))[:16]


def credential():
    """What the CLI authenticates with: a Master API key (also host-scoped, for self-hosted) or a personal login."""
    if any(k == "FLAGSMITH_API_KEY" or k.startswith("FLAGSMITH_API_KEY_") for k in os.environ):
        return "Master API key"
    p = cli(["auth", "status"])
    return "Master API key" if "master api key" in (p.stdout or "").lower() else "CLI login"


def resolve_ctx(args):
    cfg, _ = cli_json(["config"])
    project = args.project or cfg_value(cfg or {}, "project")
    env = args.environment or cfg_value(cfg or {}, "environment")
    if not project or not env:
        stop("BLOCKED", "no project/environment. Run `flagsmith init` or pass --project and --environment.")
    proj, p = cli_json(["project", "get", project])
    if proj is None:
        stop("BLOCKED", f"project {project!r}: {err(p)}")
    e, p = cli_json(["env", "get", env, "-p", proj.get("id")])
    if e is None:
        stop("BLOCKED", f"environment {env!r}: {err(p)}")
    name = e.get("name") or str(env)
    return {
        "project_id": proj.get("id"), "project": proj.get("name"),
        "env_key": e.get("api_key"), "env_id": e.get("id"), "env": name,
        "prod_like": bool(words(name) & PROD_WORDS) or not (words(name) & SAFE_WORDS),
        "cr_approvals": e.get("minimum_change_request_approvals") or 0,
        "v2_versioning": bool(e.get("use_v2_feature_versioning")),
        "api_url": cfg_value(cfg or {}, "apiUrl") or cfg_value(cfg or {}, "api") or "default",
        "credential": credential(),
    }


# ---------------------------------------------------------------- preflight
def cmd_preflight(args):
    d = fdir(args.flag)
    p = cli(["auth", "status"])
    if p.returncode != 0 and not any(k.startswith("FLAGSMITH_API_KEY") for k in os.environ):
        stop("BLOCKED", "not logged in. Ask the user to run `flagsmith login`.")
    ctx = resolve_ctx(args)
    st, p = read_flag(args.flag, ctx)
    if st is None:
        names, _ = cli_json(["feature", "list"], ctx)
        names = [n.get("name") for n in names or [] if isinstance(n, dict)]
        close = difflib.get_close_matches(args.flag, names, n=3, cutoff=0.4)
        stop("BLOCKED", f"flag {args.flag!r} not found in {ctx['env']}. Closest: {', '.join(close) or 'none'}")
    blockers, warns = [], []
    if st.get("variants") or st.get("type") == "multivariate":
        blockers.append("multivariate flag: changing the control value shifts variant traffic; out of scope")
    if ctx["cr_approvals"]:
        blockers.append(f"{ctx['env']} requires change requests ({ctx['cr_approvals']} approvals); direct writes are disabled")
    pending = load(os.path.join(d, "pending.json"))
    if pending:
        blockers.append(f"leftover canary {pending.get('canary')} from plan {pending.get('plan')}: "
                        f"run `fcc rollback {args.flag}` first")
    if st.get("value") is None:
        warns.append("current value is null: the CLI cannot restore null on rollback")
    if not st.get("enabled"):
        warns.append("flag is disabled: SDKs report the value but most code ignores disabled flags")
    if ctx["v2_versioning"]:
        warns.append("environment uses feature versioning: each write creates a version")
    if ctx["prod_like"] and ctx["credential"] == "CLI login":
        warns.append("writes will show in Flagsmith's audit log as your personal login; for agent attribution "
                     "run with a named Master API key in FLAGSMITH_API_KEY")
    sdk = os.environ.get("FLAGSMITH_ENVIRONMENT_KEY")
    if sdk and sdk != ctx["env_key"]:
        warns.append("FLAGSMITH_ENVIRONMENT_KEY points elsewhere; fcc pins its own reads to this environment")
    save(os.path.join(d, "state.json"), {"ctx": ctx, "flag": st, "at": now()})
    doc = as_json_doc(st.get("value"))
    kind = fs_type(st.get("value")) + ("/JSON" if doc is not None else "")
    segs = [seg_name(o) for o in st.get("_segments") or []]
    out(f"{'BLOCKED' if blockers else 'OK'} {args.flag} in {ctx['env']} "
        f"({'production-like' if ctx['prod_like'] else 'non-production'}; project {ctx['project']})",
        f"  value    {short(st.get('value'))}  [{kind}, {'enabled' if st.get('enabled') else 'disabled'}]",
        f"  overrides  segments: {', '.join(segs) or 'none'}; identities: {len(st['_identities'])}")
    for b in blockers:
        out(f"  BLOCKED  {b}")
    for w in warns:
        out(f"  WARN     {w}")
    if blockers:
        sys.exit(2)
    cmd_scan(args)


# ---------------------------------------------------------------- scan
SEG = re.compile(r"""\.get\(\s*["']([^"']+)["']\s*(?:,[^)]*)?\)|\[\s*["']([^"']+)["']\s*\]|\??\.([A-Za-z_]\w*)""")
ASSIGN = re.compile(r"(?:\b(?:const|let|var|final|val|auto)\s+)?([A-Za-z_$][\w$]*)\s*(?::\s*[\w<>\[\]|, ]+)?\s*(?::=|=)(?!=)")
PARSERS = [("JSON.parse", r"JSON\.parse"), ("json.loads", r"json\.loads"), ("json.Unmarshal", r"json\.Unmarshal"),
           ("Number()", r"\bNumber\("), ("parseInt", r"parseInt\("), ("parseFloat", r"parseFloat\("),
           ("int()", r"\bint\("), ("float()", r"\bfloat\(")]
PLACEHOLDER = re.compile(r"\{\{\s*[\w.]+\s*\}\}|\$\{[A-Za-z_]\w*\}|\{[A-Za-z_]\w*\}")
LITERAL_LIST = re.compile(r"""[\[{(]\s*((?:(?:"[^"\n]*"|'[^'\n]*')\s*,?\s*(?:(?://|#)[^\n]*\n\s*)?){2,})[\]})]""")
NAME_BEFORE = re.compile(r"([A-Za-z_$][\w$]*)\s*(?::[^=\n]*)?=\s*(?:new\s+Set\(|frozenset\(|set\(|Object\.freeze\()?\s*(?:\[\]string)?\s*$")


def repo_files():
    try:
        p = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, timeout=30)
        if p.returncode == 0:
            files = [f for f in p.stdout.splitlines() if not set(f.split("/")) & SKIP_DIRS]
            return [f for f in files if os.path.splitext(f)[1] in CODE_EXT and os.path.isfile(f)]
    except (OSError, subprocess.TimeoutExpired):
        pass
    found = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if os.path.splitext(f)[1] in CODE_EXT:
                found.append(os.path.relpath(os.path.join(root, f)))
    return found


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def paths_read(text, var):
    paths = set()
    for m in re.finditer(r"(?<![\w$.])" + re.escape(var) + r"\b", text):
        i, segs = m.end(), []
        while True:
            m2 = SEG.match(text, i)
            if not m2:
                break
            name = m2.group(1) or m2.group(2) or m2.group(3)
            if m2.group(3) and text[m2.end():m2.end() + 1] == "(":
                break  # method call, not a key
            segs.append(name)
            i = m2.end()
        if segs:
            paths.add(".".join(segs))
    for m in re.finditer(r"\{([^{}]*)\}\s*=\s*" + re.escape(var) + r"\b", text):
        for part in m.group(1).split(","):
            name = part.split(":")[0].split("=")[0].strip()
            if re.fullmatch(r"[A-Za-z_]\w*", name):
                paths.add(name)
    return paths


def leaves(doc, prefix=""):
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield from leaves(v, f"{prefix}.{k}" if prefix else str(k))
    else:
        yield prefix, doc


def get_path(doc, path):
    cur = doc
    for part in path.split(".") if path else []:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def set_path(doc, path, value):
    parts = path.split(".")
    cur = doc
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def scan(flag, value, files):
    doc = as_json_doc(value)
    consumers, keys = [], set()
    word = re.compile(r"(?<![\w-])" + re.escape(flag) + r"(?![\w-])")
    for f in files:
        text = read_text(f)
        if flag not in text:
            continue
        lines = text.splitlines()
        for n, line in enumerate(lines, 1):
            m = word.search(line)
            if not m or line.lstrip().startswith(("//", "#", "*", "/*", "--")):
                continue  # no hit, or a comment
            parse = next((label for label, rx in PARSERS if re.search(rx, line)), "")
            var, found = None, set()
            d = re.search(r"\{([^{}]*)\}\s*=", line[: m.start()])
            if d:
                found |= {p.split(":")[0].split("=")[0].strip() for p in d.group(1).split(",")}
            a = [x for x in ASSIGN.finditer(line[: m.start()])]
            if a and not d:
                var = a[-1].group(1)
            if var and not parse:
                pm = re.search(r"([A-Za-z_$][\w$]*)\s*(?::\s*\w+)?\s*=\s*(?:JSON\.parse|json\.loads)\(\s*"
                               + re.escape(var) + r"\b", text)
                if pm:
                    parse = "JSON.parse" if "JSON" in pm.group(0) else "json.loads"
                    var = pm.group(1)
            dynamic = False
            if var:
                found |= paths_read(text, var)
                if re.search(r"[(,]\s*" + re.escape(var) + r"\s*[,)]", text):
                    dynamic = True  # the whole value is passed along: lock every key
                dynamic = dynamic or bool(re.search(r"(?<![\w$.])" + re.escape(var)
                                         + r"(?:\??\.[A-Za-z_]\w*|\[\s*[\"'][^\"']+[\"']\s*\])*\??\.?\[\s*[^\s\"'\]]", text))
            found = {k for k in found if re.fullmatch(r"[\w.]+", k or "")}
            keys |= found
            fmt = bool(var and re.search(r"(?<![\w$.])" + re.escape(var) + r"(?:\??\.[A-Za-z_]\w*|\[[^\]]+\])*\.format\(", text))
            consumers.append({"file": f, "line": n, "parse": parse, "keys": sorted(found), "dynamic": dynamic,
                              "formats": fmt})
    required, shape_locked = {}, False
    if doc is not None:
        for k in sorted(keys):
            ok, v = get_path(doc, k)
            if ok:
                required[k] = jtype(v)
        if not required or any(not c["keys"] or c.get("dynamic") for c in consumers):
            # no consumers, or some code reads the whole value without naming keys: lock every current key
            required, shape_locked = {k: jtype(v) for k, v in leaves(doc)}, True
    enums, holders = {}, {}
    strings = list(leaves(doc)) if isinstance(doc, dict) else [("", value)]
    for path, v in strings:
        if not isinstance(v, str):
            continue
        toks = sorted(set(PLACEHOLDER.findall(v)))
        if toks:
            holders[path] = toks
        if len(v) > 100 or "\n" in v or not v:
            continue
        for f in files:
            text = read_text(f)
            if v not in text:
                continue
            for m in LITERAL_LIST.finditer(text):
                vals = re.findall(r""""([^"\n]*)"|'([^'\n]*)'""", m.group(1))
                vals = [a or b for a, b in vals]
                if v in vals and len(vals) >= 2:
                    line_start = text.rfind("\n", 0, m.start()) + 1
                    nm = NAME_BEFORE.search(text[line_start:m.start()])
                    ln = text.count("\n", 0, m.start()) + 1
                    enums[path] = {"values": vals, "source": f"{f}:{ln} {nm.group(1) if nm else 'list'}"}
                    break
            if path in enums:
                break
    arrays, item_keys = {}, {}
    pairs = list(leaves(doc)) if isinstance(doc, dict) else ([("", doc)] if isinstance(doc, list) else [])
    for k, v in pairs:
        if isinstance(v, list) and v and len({jtype(x) for x in v}) == 1:
            arrays[k] = jtype(v[0])
            if isinstance(v[0], dict):
                common = set.intersection(*[set(x) for x in v])
                item_keys[k] = {kk: jtype(v[0][kk]) for kk in sorted(common)}
    numeric = bool(re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", value)) if isinstance(value, str) else False
    numeric = numeric or any(c["parse"] in ("Number()", "parseInt", "parseFloat", "int()", "float()") for c in consumers)
    return {"flag": flag, "fs_type": fs_type(value), "json": doc is not None, "arrays": arrays, "numeric": numeric,
            "item_keys": item_keys, "formats": any(c.get("formats") for c in consumers),
            "consumers": consumers, "required": required, "shape_locked": shape_locked, "enums": enums,
            "placeholders": holders, "files_scanned": len(files)}


def cmd_scan(args):
    d = fdir(args.flag)
    st = load(os.path.join(d, "state.json"))
    if not st:
        stop("BLOCKED", f"run `fcc preflight {args.flag}` first")
    files = repo_files()
    c = scan(args.flag, st["flag"].get("value"), files)
    save(os.path.join(d, "contract.json"), c)
    cons = c["consumers"]
    out(f"SCAN {args.flag}: {len(cons)} read site(s) in {c['files_scanned']} code files")
    for x in cons[:6]:
        keys = ", ".join(x["keys"][:5]) + (" ..." if len(x["keys"]) > 5 else "")
        out(f"  {x['file']}:{x['line']}  {x['parse'] or 'raw'}  {('reads ' + keys) if keys else ''}".rstrip())
    if len(cons) > 6:
        out(f"  ... {len(cons) - 6} more (see contract.json)")
    for path, e in list(c["enums"].items())[:3]:
        out(f"  allow-list  {path or 'value'} must be one of {e['source']}: {short(', '.join(e['values']), 70)}")
    for path, toks in list(c["placeholders"].items())[:3]:
        out(f"  keeps       {path or 'value'} placeholders {' '.join(toks)}")
    if not cons:
        out(f"  WARN no consumers in {c['files_scanned']} files here (other services unchecked); "
            "every current key and type is locked")
    elif c.get("shape_locked") and c.get("json"):
        out("  WARN the code reads the flag without naming keys; every current key and type is locked")
    out(f"  contract -> {os.path.join(d, 'contract.json')}")


# ---------------------------------------------------------------- check
def strict_json(text):
    def reject(name):
        raise json.JSONDecodeError(f"{name} is not valid JSON (JSON.parse rejects it)", text, text.find(name))
    def number(x):
        f = float(x)
        if f in (float("inf"), float("-inf")):
            raise json.JSONDecodeError(f"{x} overflows to Infinity", text, text.find(x))
        return f
    return json.loads(text, parse_constant=reject, parse_float=number)


SMART = {"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'"}


def json_diff(a, b, limit=6):
    if not (isinstance(a, dict) and isinstance(b, dict)):
        return [f"{short(a, 40)} -> {short(b, 40)}"]
    fa, fb = dict(leaves(a)), dict(leaves(b))
    rows = []
    for k in sorted(set(fa) | set(fb)):
        if k not in fb:
            rows.append(f"- {k} (removed)")
        elif k not in fa:
            rows.append(f"+ {k}: {short(fb[k], 40)}")
        elif fa[k] != fb[k]:
            rows.append(f"~ {k}: {short(fa[k], 30)} -> {short(fb[k], 30)}")
    return (rows[:limit] + ([f"... {len(rows) - limit} more"] if len(rows) > limit else [])) or ["no change"]


def check_value(current, contract, raw):
    """Return (ok, problems, warnings, fixed_text_or_None, typed_value)."""
    problems, warns, fixed = [], [], None
    t = fs_type(current)
    if t == "integer":
        m = re.fullmatch(r"\s*([+-]?\d+)\s*([A-Za-z%]+)?\s*", raw)
        f = re.fullmatch(r"\s*([+-]?\d+)\.0+\s*", raw)
        if m and not m.group(2):
            val = int(m.group(1))
            if current and (val > 10 * abs(current) or val * 10 < abs(current)):
                warns.append(f"large change: {current} -> {val} (more than 10x)")
            return True, [], warns, None, val
        if m or f:
            digits = (m or f).group(1)
            problems.append(f"{raw.strip()!r} is not an integer; the flag is integer and code reads a number")
            return False, problems, warns, digits, None
        problems.append(f"{raw.strip()!r} is not an integer (flag type is integer)")
        return False, problems, warns, None, None
    if t == "boolean":
        if raw.strip().lower() in ("true", "false"):
            return True, [], warns, None, raw.strip().lower() == "true"
        problems.append(f"{raw.strip()!r} is not true/false (flag type is boolean)")
        return False, problems, warns, None, None
    # string flags (plain or JSON)
    cur_doc = as_json_doc(current)
    if cur_doc is None:
        val = raw
        if not val.strip():
            problems.append("the new value is empty")
        elif val != val.strip() and current == current.strip():
            problems.append("the new value has leading/trailing whitespace the current one doesn't")
            fixed = val.strip()
        if contract.get("numeric") and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", val) and \
                re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", current or ""):
            a_, b_ = float(current), float(val)
            if a_ and ((a_ > 0) != (b_ > 0) or abs(b_) > 10 * abs(a_) or abs(b_) * 10 < abs(a_)):
                warns.append(f"large change: {current} -> {val.strip()} (sign change or more than 10x)")
        if contract.get("numeric") and not re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", val):
            num = re.match(r"\s*(-?\d+(\.\d+)?)", val)
            problems.append(f"{val.strip()!r} is not a number; the current value is numeric text the code parses as a number")
            fixed = num.group(1) if num else None
        for path, toks in (contract.get("placeholders") or {}).items():
            lost = [x for x in toks if x not in val]
            if lost and path == "":
                problems.append(f"drops placeholder(s) {' '.join(lost)} that the code fills")
                fixed = val.rstrip() + "\n\n" + " ".join(lost)
        e = (contract.get("enums") or {}).get("")
        if e and val not in e["values"]:
            close = difflib.get_close_matches(val, e["values"], n=1, cutoff=0.6)
            problems.append(f"{val!r} is not in {e['source']}" + (f"; closest: {close[0]}" if close else ""))
            fixed = close[0] if close else None
        if contract.get("formats"):
            known = set((contract.get("placeholders") or {}).get("") or [])
            new = sorted(set(PLACEHOLDER.findall(val)) - known)
            stray = PLACEHOLDER.sub("", val).replace("{{", "").replace("}}", "")
            doubled = [k for k in known if "{" + k + "}" in val]
            if new or "{" in stray or "}" in stray or doubled:
                problems.append("the code .format()s this string: new, stray or doubled braces would break it")
        if as_json_doc(val) is not None:
            warns.append("the new value looks like JSON but the current value is plain text")
        return (not problems), problems, warns, fixed, val
    text = raw.strip()
    try:
        doc = strict_json(text)
    except ValueError as e1:
        rep = "".join(SMART.get(ch, ch) for ch in text)
        rep = re.sub(r",(\s*[}\]])", r"\1", rep)
        try:
            doc = strict_json(rep)
            problems.append(f"invalid JSON ({e1.msg} at char {e1.pos}); repaired quotes/trailing commas")
        except ValueError:
            problems.append(f"invalid JSON ({e1.msg} at char {e1.pos}); the code's JSON parse would throw")
            return False, problems, warns, None, None
    if jtype(doc) != jtype(cur_doc):
        problems.append(f"top-level JSON is {jtype(doc)}, code expects {jtype(cur_doc)}")
        return False, problems, warns, None, None
    fix = json.loads(json.dumps(doc))
    fixable = True
    for path, want in (contract.get("required") or {}).items():
        ok, v = get_path(doc, path)
        src = next((f"{c['file']}:{c['line']}" for c in contract.get("consumers", []) if path in c["keys"]), "current shape")
        if not ok:
            problems.append(f"drops {path}, which {src} reads")
            set_path(fix, path, get_path(cur_doc, path)[1])
        elif jtype(v) != want:
            problems.append(f"{path} is {jtype(v)}, {src} expects {want}")
            if want == "number" and isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
                set_path(fix, path, float(v) if "." in v else int(v))
            else:
                fixable = False
    for path, et in (contract.get("arrays") or {}).items():
        ok, v = get_path(doc, path) if path else (True, doc)
        if ok and isinstance(v, list):
            bad = [x for x in v if jtype(x) != et]
            if bad:
                problems.append(f"{path or 'value'} must hold only {et} items; got {short(bad[0], 30)}")
                fixable = False
            elif not v:
                warns.append(f"{path or 'value'} is now empty (it had items)")
            for want_k, want_t in ((contract.get("item_keys") or {}).get(path) or {}).items():
                miss = [x for x in v if isinstance(x, dict) and (want_k not in x or jtype(x[want_k]) != want_t)]
                if miss:
                    problems.append(f"items in {path or 'value'} must keep {want_k} ({want_t}); one doesn't")
                    fixable = False
                    break
    for path, e in (contract.get("enums") or {}).items():
        ok, v = get_path(doc, path)
        if ok and v not in e["values"]:
            close = difflib.get_close_matches(str(v), e["values"], n=1, cutoff=0.6)
            problems.append(f"{path} {short(v, 30)!s} is not in {e['source']}" + (f"; closest: {close[0]}" if close else ""))
            if close:
                set_path(fix, path, close[0])
            else:
                fixable = False
    for path, v in (list(leaves(doc)) if isinstance(doc, dict) else []):
        if isinstance(v, str):
            known = set((contract.get("placeholders") or {}).get(path) or [])
            new = sorted(set(PLACEHOLDER.findall(v)) - known)
            stray = re.sub(r"\{\{|\}\}", "", PLACEHOLDER.sub("", v))
            if contract.get("formats") and (new or "{" in stray or "}" in stray):
                problems.append(f"{path} adds braces {short(' '.join(new) or '{ }', 30)}; the code .format()s this "
                                "string, so they must be escaped as {{ }}")
                fixable = False
            elif new:
                warns.append(f"{path} adds placeholder(s) {' '.join(new)} that no code here fills")
    for path, toks in (contract.get("placeholders") or {}).items():
        ok, v = get_path(doc, path)
        if ok and isinstance(v, str):
            lost = [x for x in toks if x not in v]
            if lost:
                problems.append(f"{path} drops {' '.join(lost)}, which the code fills in")
                set_path(fix, path, get_path(fix, path)[1].rstrip() + "\n\n" + " ".join(lost))
    if isinstance(doc, dict):
        for k, old in leaves(cur_doc):
            ok, new = get_path(doc, k)
            if ok and jtype(old) == "number" and jtype(new) == "number" and old:
                if (old > 0) != (new > 0) or abs(new) > 10 * abs(old) or abs(new) * 10 < abs(old):
                    warns.append(f"{k}: {old} -> {new} (sign change or more than 10x)")
    added = sorted(set(dict(leaves(doc))) - set(dict(leaves(cur_doc)))) if isinstance(doc, dict) else []
    if added:
        warns.append(f"adds {', '.join(added[:4])}: no code here reads it yet")
    compact = json.dumps(cur_doc, ensure_ascii=False, separators=(",", ":")) == current.strip()
    dump = (lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))) if compact else \
        (lambda o: json.dumps(o, ensure_ascii=False))
    if problems:
        return False, problems, warns, (dump(fix) if fixable else None), None
    return True, [], warns, None, text if text == raw.strip() else dump(doc)


def load_check_inputs(flag):
    d = fdir(flag)
    st = load(os.path.join(d, "state.json"))
    c = load(os.path.join(d, "contract.json"))
    if not st or not c:
        stop("BLOCKED", f"run `fcc preflight {flag}` and `fcc scan {flag}` first")
    try:
        with open(os.path.join(d, "proposed.txt"), encoding="utf-8") as fh:
            raw = fh.read()
    except OSError:
        stop("BLOCKED", f"write the proposed value to {os.path.join(d, 'proposed.txt')} first")
    if raw.endswith("\n"):
        raw = raw[:-1]
    return d, st, c, raw


def cmd_check(args, cur=None):
    d, st, c, raw = load_check_inputs(args.flag)
    cur = st["flag"].get("value") if cur is None else cur
    ok, problems, warns, fixed, val = check_value(cur, c, raw)
    fixed_path = os.path.join(d, "proposed.fixed.txt")
    if ok:
        if os.path.exists(fixed_path):
            os.remove(fixed_path)
        out(f"PASS {args.flag}")
        for row in json_diff(as_json_doc(cur) if as_json_doc(cur) is not None else cur,
                             as_json_doc(val) if as_json_doc(val) is not None else val):
            out(f"  {row}")
        for w in warns:
            out(f"  WARN {w}")
        return
    out(f"FAIL {args.flag}: {len(problems)} problem(s); nothing was written to Flagsmith")
    for p_ in problems[:5]:
        out(f"  - {p_}")
    if fixed is not None:
        with open(fixed_path, "w", encoding="utf-8") as fh:
            fh.write(fixed)
        out(f"  fix: {fixed_path}  ({short(fixed, 70)})")
    sys.exit(3)


# ---------------------------------------------------------------- plan
def code_for(plan, phase):
    """Approval code bound to the exact flag, project, environment, value, type, canary and state."""
    ctx = plan.get("ctx") or {}
    bound = [plan.get("id"), plan.get("flag"), ctx.get("project_id"), ctx.get("env_key"), plan.get("proposed"),
             plan.get("fs_type"), plan.get("canary"), plan.get("fp_before"), plan.get("proposed_sha"),
             plan.get("contract_sha"), plan.get("smoke"), phase]
    return sha(plan["nonce"] + json.dumps(bound, sort_keys=True, ensure_ascii=False))[:6]


def rollback_cmd(flag, before, ctx):
    v = before.get("value")
    t = fs_type(v)
    if t == "null":
        return "(old value was null: restore with `flagsmith api` PATCH; see references/safety-policy.md)"
    val = json.dumps(v) if t != "string" else v
    parts = ["flagsmith", "flag", "update", flag, f"--value={val}", "--type", t,
             "-p", str(ctx["project_id"]), "-e", ctx["env_key"], "--yes"]
    return " ".join(shlex.quote(x) for x in parts)


def canary_undo(flag, canary, ctx):
    kind, target = canary.split(":", 1)
    opt = "--identifier" if kind == "identity" else "--segment"
    parts = ["flagsmith", "flag", "delete", flag, opt, target, "-p", str(ctx["project_id"]), "-e", ctx["env_key"], "--yes"]
    return " ".join(shlex.quote(x) for x in parts)


def identity_known(target, ctx):
    """True/False if Flagsmith has seen this identifier; None if it can't tell."""
    seen = None
    for path in ("edge-identities", "identities"):
        p = cli(["api", f"api/v1/environments/{ctx['env_key']}/{path}/?q={target}", "--json"])
        try:
            rows = json.loads(p.stdout).get("results") if p.returncode == 0 else None
        except (ValueError, AttributeError):
            rows = None
        if rows is None:
            continue
        if any(isinstance(r, dict) and r.get("identifier") == target for r in rows):
            return True
        seen = False
    return seen


def pick_canary(spec, flag, st, ctx, warns=None, allow_new=False):
    warns = warns if warns is not None else []
    if spec == "none":
        return "none"
    if spec == "auto":
        segs, _ = cli_json(["segment", "list"], ctx)
        names = [s.get("name") for s in segs or [] if isinstance(s, dict) and words(s.get("name")) & CANARY_WORDS]
        if not names:
            stop("ASK", "no internal/beta segment found. Ask the user for a canary identity or segment, "
                        "or use --canary none.", 4)
        spec = "segment:" + names[0]
    if ":" not in spec or spec.split(":", 1)[0] not in ("identity", "segment") or not spec.split(":", 1)[1]:
        stop("BLOCKED", "--canary must be identity:<id>, segment:<name>, auto or none")
    kind, target = spec.split(":", 1)
    if kind == "identity":
        if any(ident_name(o) == target for o in st.get("_identities") or []):
            stop("BLOCKED", f"identity {target} already has its own value for {flag}; pick another canary "
                            "(deleting the canary later would erase it)")
        p = cli(["flag", "get", flag, "--identifier", target, "--json"], ctx)
        if p.returncode == 0:
            stop("BLOCKED", f"identity {target} already has an override for {flag}; pick another canary")
        if not re.search(r"not found|no override|does not have|404", (p.stderr or "") + (p.stdout or ""), re.I):
            stop("FAILED", f"could not confirm identity {target} has no override: {err(p)}")
        known = identity_known(target, ctx)
        if known is False and not allow_new:
            stop("BLOCKED", f"identity {target} has never been seen in {ctx['env']}: check the spelling, or pass "
                            "--new-identity if the user really wants a brand-new identity as the canary")
        if known is None:
            warns.append(f"could not confirm identity {target} exists")
    else:
        segs, p = cli_json(["segment", "list"], ctx)
        match = [s for s in segs or [] if isinstance(s, dict) and (s.get("name") == target or str(s.get("id")) == target)]
        if len(match) != 1:
            stop("BLOCKED", f"segment {target!r} not found or ambiguous")
        name, sid = match[0].get("name"), str(match[0].get("id"))
        for o in st.get("_segments") or []:
            seg = o.get("segment") if isinstance(o.get("segment"), dict) else {}
            if seg_name(o) == name or str(seg.get("id")) == sid:
                stop("BLOCKED", f"segment {name} already overrides {flag}; pick another canary")
        spec = "segment:" + name
    return spec


def cmd_plan(args):
    d = fdir(args.flag)
    pre = load(os.path.join(d, "state.json"))
    c = load(os.path.join(d, "contract.json"))
    if not pre or not c:
        stop("BLOCKED", f"run `fcc preflight {args.flag}` and `fcc scan {args.flag}` first")
    ctx = pre["ctx"]
    same_target(args, ctx)
    st, p = read_flag(args.flag, ctx)
    if st is None:
        stop("FAILED", f"could not read {args.flag}: {err(p)}")
    if load(os.path.join(d, "pending.json")):
        stop("BLOCKED", f"a canary from an earlier plan is still live; run `fcc rollback {args.flag}`")
    _, _, c2, raw = load_check_inputs(args.flag)
    ok, problems, warns, _, val = check_value(st.get("value"), c, raw)
    if not ok:
        cmd_check(args, cur=st.get("value"))  # prints the problems and the fix, exits 3
    fresh = scan(args.flag, st.get("value"), repo_files())
    weaker = [k for k in ("required", "enums", "placeholders", "arrays", "item_keys")
              if set((fresh.get(k) or {})) - set((c.get(k) or {}))]
    weaker += [f"enum {p_}" for p_, e in (fresh.get("enums") or {}).items()
               if set(((c.get("enums") or {}).get(p_) or {}).get("values") or []) - set(e["values"])]
    weaker += [k for k in ("numeric", "formats", "shape_locked") if fresh.get(k) and not c.get(k)]
    if weaker:
        stop("FAIL", f"contract.json is weaker than a fresh scan ({', '.join(weaker)}). Delete it and re-run "
                     f"`fcc preflight {args.flag}`; only add checks by hand, never remove them.", 3)
    canary = pick_canary(args.canary, args.flag, st, ctx, warns, allow_new=args.new_identity)
    if canary == "none" and ctx["prod_like"] and not args.allow_no_canary:
        stop("BLOCKED", f"{ctx['env']} looks like production: a canary is required. Use --allow-no-canary only "
                        "if the user explicitly asked to skip it.")
    t = fs_type(st.get("value"))
    wire = val if t == "string" else json.dumps(val)
    plan = {"id": secrets.token_hex(3), "nonce": secrets.token_hex(16), "flag": args.flag, "ctx": ctx,
            "before": {k: st.get(k) for k in ("value", "enabled", "_segments")},
            "before_identities": st.get("_identities"), "fp_before": fingerprint(st, canary),
            "fs_type": t, "proposed": wire, "proposed_typed": val, "proposed_sha": sha(raw), "canary": canary,
            "contract_sha": sha(json.dumps(c, sort_keys=True)), "smoke": args.smoke,
            "created": now(), "phase": "planned", "events": [], "warnings": warns}
    first = "rollout" if canary == "none" else "canary"
    plan["expires"] = {first: now() + CODE_TTL}
    code = code_for(plan, first)
    save(os.path.join(d, "plan.json"), plan)
    cur_doc, new_doc = as_json_doc(st.get("value")), as_json_doc(wire)
    diff = json_diff(cur_doc if cur_doc is not None else st.get("value"), new_doc if new_doc is not None else val)
    cons = c.get("consumers") or []
    masks = [f'segment "{seg_name(o)}"' for o in st.get("_segments") or []]
    n_ids = len(st.get("_identities") or [])
    if n_ids:
        masks.append(f"{n_ids} identity override(s)")
    out(f"PLAN {plan['id']}  {args.flag} in {ctx['env']}{' (PRODUCTION-LIKE)' if ctx['prod_like'] else ''}"
        f"  project {ctx['project']}")
    out(f"  before   {short(st.get('value'), 70)}  [{t}{'/JSON' if cur_doc is not None else ''}]")
    for row in diff:
        out(f"  change   {row}")
    checked = ", ".join(sorted({x['file'] for x in cons})[:3]) or "no consumers found (shape locked)"
    out(f"  code     checked against {checked}")
    out(f"  masked   {', '.join(masks) + ': keep their own value, not changed' if masks else 'nothing: every user gets the new value'}")
    if canary != "none":
        out(f"  phase 1  canary {canary} only; verify Admin read-back"
            f"{' + eval for that identity' if canary.startswith('identity:') else ''}")
        if args.smoke:
            out(f"  smoke    {args.smoke}  (run as the canary; a failure removes the canary)")
        out(f"  phase 2  whole {ctx['env']} environment, then remove the canary (needs a second approval)")
        out(f"  undo 1   {canary_undo(args.flag, canary, ctx)}")
    else:
        out(f"  phase 1  whole {ctx['env']} environment (no canary)")
    out(f"  undo 2   fcc rollback {args.flag}   (restores {short(st.get('value'), 40)})")
    out("  auto     if read-back verification fails, fcc restores the before value itself")
    for w in warns:
        out(f"  WARN     {w}")
    out(f"Reply APPROVE {code} to run phase 1 exactly as planned (expires {hhmm(plan['expires'][first])}).")


# ---------------------------------------------------------------- record
def record(plan, status, lines):
    os.makedirs(RECORDS, exist_ok=True)
    day = datetime.date.today().isoformat()
    path = os.path.join(RECORDS, f"{day}-{plan['flag']}-{plan['id']}.md")
    ctx = plan["ctx"]
    plan["events"].append({"at": datetime.datetime.now().isoformat(timespec="seconds"), "status": status, "lines": lines})
    body = [f"# Config change {plan['id']}: {plan['flag']} ({status})", "",
            f"- Environment: {ctx['env']} (project {ctx['project']}, API {ctx['api_url']})",
            f"- Written by: AI agent via fcc, credential: {ctx['credential']}",
            f"- Approved in chat with codes {', '.join(e['code'] for e in plan.get('approvals', [])) or 'none yet'} "
            "(fcc checks the code, not who typed it; the Claude Code hook in integrations/ checks the user's message)",
            f"- Before: `{short(plan['before']['value'], 200)}` ({plan['fs_type']}, "
            f"{'enabled' if plan['before']['enabled'] else 'disabled'})",
            f"- After: `{short(plan['proposed'], 200)}`",
            f"- Canary: {plan['canary']}",
            f"- Rollback: `fcc rollback {plan['flag']} --plan {plan['id']}` (drift-checked, needs a new code). "
            f"Last resort by hand: `{rollback_cmd(plan['flag'], plan['before'], ctx)}`", "", "## Events"]
    for e in plan["events"]:
        body.append(f"- {e['at']} **{e['status']}**")
        body += [f"  - {l}" for l in e["lines"]]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(body) + "\n")
    live = load(os.path.join(STATE, plan["flag"], "plan.json")) or {}
    if live.get("id") in (None, plan["id"]):
        save(os.path.join(STATE, plan["flag"], "plan.json"), plan)  # keep the event log on the live plan
    os.makedirs(os.path.join(STATE, plan["flag"], "plans"), exist_ok=True)
    save(os.path.join(STATE, plan["flag"], "plans", plan["id"] + ".json"), plan)  # history, for rollback --plan
    return path


def audit_lines(ctx):
    p = cli(["api", f"api/v1/projects/{ctx['project_id']}/audit/?page_size=5", "--json"])  # works on Cloud and self-hosted
    if p.returncode != 0:
        return [f"Flagsmith audit log: not readable here ({err(p)[:70]})"]
    try:
        data = json.loads(p.stdout)
    except ValueError:
        return []
    rows = []
    for r in (data.get("results") if isinstance(data, dict) else data) or []:
        env = r.get("environment")
        env = env.get("id") if isinstance(env, dict) else env
        if env not in (None, ctx["env_id"]):
            continue
        who = r.get("author") or {}
        who = who.get("email") if isinstance(who, dict) else who
        key = r.get("master_api_key") or {}
        key = key.get("name") if isinstance(key, dict) else key
        rows.append(f"Flagsmith audit #{r.get('id')} by {('API key ' + key) if key else (who or '?')}: "
                    f"{short(r.get('log', ''), 60)}")
    return rows[:2] or ["Flagsmith audit log: no entries returned (audit logs may need a paid plan)"]


# ---------------------------------------------------------------- apply
def typed_equal(a, b):
    return a == b and type(a) is type(b) if not isinstance(a, str) else a == b


def readback(plan, target=None):
    flag, ctx = plan["flag"], plan["ctx"]
    args = ["flag", "get", flag] + (target or [])
    data, p = cli_json(args, ctx)
    return (data.get("value") if data else None), (data is not None), p


def poll_eval(plan, identity=None, want=None, seconds=30):
    args = ["eval", plan["flag"]] + (["--identity", identity] if identity else [])
    t0, last = time.time(), None
    while time.time() - t0 < seconds:
        data, p = cli_json(args, plan["ctx"])
        last = data.get("value") if data else None
        if data is not None and typed_equal(last, want):
            return True, last, round(time.time() - t0)
        time.sleep(3)
    return False, last, round(time.time() - t0)


def check_code(plan, phase, code):
    if plan.get("phase") in ("applied", "rolled_back", "aborted"):
        stop("BLOCKED", f"plan {plan['id']} is {plan['phase']}; make a new plan")
    if code != code_for(plan, phase):
        stop("BLOCKED", f"code {code!r} does not match plan {plan['id']} phase {phase}. "
                        "Only the user's own APPROVE <code> message counts.")
    if now() > plan.get("expires", {}).get(phase, 0):
        hint = (f"run `fcc apply {plan['flag']} --phase rollout --renew --code -` for a new code"
                if phase == "rollout" and plan.get("phase") == "canary_ok" else "run `fcc plan` again")
        stop("BLOCKED", f"approval code expired at {hhmm(plan['expires'][phase])}; {hint}")


def write_value(plan, target=None):
    flag, ctx = plan["flag"], plan["ctx"]
    args = ["flag", "update", flag, f"--value={plan['proposed']}", "--type", plan["fs_type"]] + (target or []) + ["--yes"]
    return cli(args, ctx)


def restore_before(plan):
    b = plan["before"]
    t = fs_type(b["value"])
    if t == "null":
        return False, "old value was null; restore by hand (see record)"
    val = b["value"] if t == "string" else json.dumps(b["value"])
    p = cli(["flag", "update", plan["flag"], f"--value={val}", "--type", t, "--yes"], plan["ctx"])
    if p.returncode != 0:
        return False, err(p)
    v, ok, _ = readback(plan)
    good = ok and typed_equal(v, b["value"])
    return good, ("restored" if good else f"read-back after restore shows {short(v, 50)}" if ok else "read-back failed")


def cmd_apply(args):
    d = fdir(args.flag)
    plan = load(os.path.join(d, "plan.json"))
    if not plan:
        stop("BLOCKED", f"no plan. Run `fcc plan {args.flag}` first")
    phase = args.phase
    if phase == "rollout" and plan["canary"] != "none" and plan["phase"] != "canary_ok":
        stop("BLOCKED", "phase 2 needs a verified canary first")
    if phase == "canary" and plan["canary"] == "none":
        stop("BLOCKED", "this plan has no canary; use --phase rollout")
    if args.renew:
        if not (phase == "rollout" and plan.get("phase") == "canary_ok"):
            stop("BLOCKED", "--renew only refreshes the phase-2 code after a verified canary")
        plan["nonce"] = secrets.token_hex(16)
        plan["expires"]["rollout"] = now() + CODE_TTL
        save(os.path.join(d, "plan.json"), plan)
        stop("RENEWED", f"canary still in place. Reply APPROVE {code_for(plan, 'rollout')} to roll out "
                        f"(expires {hhmm(plan['expires']['rollout'])}).", 0)
    same_target(args, plan["ctx"])
    check_code(plan, phase, args.code)
    try:
        with open(os.path.join(d, "proposed.txt"), encoding="utf-8") as fh:
            raw = fh.read()
    except OSError:
        raw = ""
    if sha(raw[:-1] if raw.endswith("\n") else raw) != plan["proposed_sha"]:
        stop("BLOCKED", "proposed.txt changed after the plan was approved; run `fcc plan` again")
    plan.setdefault("approvals", []).append({"phase": phase, "code": args.code, "at": now()})
    ctx, flag = plan["ctx"], plan["flag"]
    st, p = read_flag(flag, ctx)
    if st is None:
        stop("FAILED", f"could not read {flag}: {err(p)}")
    if fingerprint(st, plan["canary"]) != plan["fp_before"]:
        plan["phase"] = "aborted"
        save(os.path.join(d, "plan.json"), plan)
        path = record(plan, "DRIFT", ["live state changed since the plan; nothing written",
                                      f"live value now {short(st.get('value'), 80)}"])
        stop("DRIFT", f"{flag} changed since the plan (now {short(st.get('value'), 50)}). Nothing written. "
                      f"Re-run preflight and plan. Record: {path}")
    want = plan["proposed_typed"]
    if phase == "canary":
        kind, target = plan["canary"].split(":", 1)
        opt = ["--identifier", target] if kind == "identity" else ["--segment", target]
        pend = load(os.path.join(d, "pending.json")) or {}
        already = False
        if pend.get("plan") == plan["id"]:  # re-run after PENDING: re-verify only
            v0, ok0, _ = readback(plan, opt)
            already = ok0 and typed_equal(v0, want)
        save(os.path.join(d, "pending.json"), {"plan": plan["id"], "canary": plan["canary"], "at": now()})
        p = write_value(plan, opt) if not already else subprocess.CompletedProcess([], 0, "", "")
        if p.returncode != 0:
            os.remove(os.path.join(d, "pending.json"))
            plan["phase"] = "aborted"
            save(os.path.join(d, "plan.json"), plan)
            path = record(plan, "FAILED", [f"canary write failed: {err(p)}"])
            stop("FAILED", f"canary write failed: {err(p)}. Record: {path}")
        v, ok, _ = readback(plan, opt)
        if not (ok and typed_equal(v, want)):
            pd = cli(["flag", "delete", flag] + opt + ["--yes"], ctx)
            if pd.returncode != 0:
                save(os.path.join(d, "plan.json"), plan)
                path = record(plan, "FAILED", [f"canary read-back mismatch ({short(v, 60)}); removing the override "
                                               f"FAILED: {err(pd)}"])
                stop("FAILED", f"canary read-back did not match and the override could NOT be removed ({err(pd)}). "
                               f"Run `fcc rollback {flag}`. Record: {path}")
            os.remove(os.path.join(d, "pending.json"))
            plan["phase"] = "rolled_back"
            save(os.path.join(d, "plan.json"), plan)
            path = record(plan, "ROLLED_BACK", [f"canary read-back mismatch ({short(v, 60)}); override removed"])
            stop("ROLLED_BACK", f"canary read-back did not match; override removed. Record: {path}")
        lines = [f"ran: flagsmith flag update {flag} --value=<proposed.txt> --type {plan['fs_type']} {' '.join(opt)} --yes",
                 f"Admin read-back for {target}: matches"]
        if kind == "identity":
            ok_e, got, secs = poll_eval(plan, target, want)
            if not ok_e:
                save(os.path.join(d, "plan.json"), plan)
                record(plan, "PENDING", lines + [f"eval for {target} still returns {short(got, 60)} after {secs}s"])
                stop("PENDING", f"override saved but Edge eval for {target} not updated after {secs}s. "
                                f"Re-run the same apply command to re-verify; nothing else changes.")
            lines.append(f"eval --identity {target}: new value after {secs}s")
            _, others, _ = poll_eval(plan, None, plan["before"]["value"], seconds=3)
            if typed_equal(others, plan["before"]["value"]):
                lines.append("eval without identity: still the old value")
            else:
                lines.append(f"WARN eval without identity ALREADY returns {short(others, 40)}: check for another change")
        healthy = None
        if plan.get("smoke") and kind != "identity":
            lines.append("smoke skipped: it needs an identity canary")
        if plan.get("smoke") and kind == "identity":
            cmd = [x.replace("{identity}", target) for x in shlex.split(plan["smoke"])]
            env = dict(os.environ, FLAGSMITH_ENVIRONMENT_KEY=ctx["env_key"], FLAGSMITH_ENVIRONMENT=ctx["env_key"])
            try:
                sp = subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=env)
                healthy, tail = sp.returncode == 0, ((sp.stdout or "") + (sp.stderr or "")).strip().splitlines()[-1:]
            except (OSError, subprocess.TimeoutExpired) as e:
                healthy, tail = False, [str(e)[:80]]
            lines.append(f"smoke `{plan['smoke']}`: {'passed' if healthy else 'FAILED'} {short(' '.join(tail), 60)}")
            if not healthy:
                pd = cli(["flag", "delete", flag] + opt + ["--yes"], ctx)
                if pd.returncode == 0:
                    os.remove(os.path.join(d, "pending.json"))
                plan["phase"] = "rolled_back" if pd.returncode == 0 else plan["phase"]
                save(os.path.join(d, "plan.json"), plan)
                path = record(plan, "CANARY_FAILED", lines + [f"canary override {'removed' if pd.returncode == 0 else 'NOT removed: ' + err(pd)}"])
                stop("CANARY_FAILED", f"smoke check failed as {target}; canary "
                                      f"{'removed' if pd.returncode == 0 else 'NOT removed, run fcc rollback'}. Record: {path}")
        plan["phase"] = "canary_ok"
        plan["expires"]["rollout"] = now() + CODE_TTL
        save(os.path.join(d, "plan.json"), plan)
        status = "CANARY OK" if healthy else "CANARY STORED"
        path = record(plan, status.replace(" ", "_"), lines)
        out(f"{status}  {flag} = {short(want, 60)} for {plan['canary']} only"
            f"{'' if healthy else ' (stored and evaluated; no smoke check given)'}")
        for l in lines:
            out(f"  {l}")
        out(f"  record   {path}")
        out(f"Reply APPROVE {code_for(plan, 'rollout')} to roll out to the whole {ctx['env']} environment "
            f"(expires {hhmm(plan['expires']['rollout'])}).")
        return
    # rollout
    if plan["canary"] != "none":
        kind, target = plan["canary"].split(":", 1)
        opt = ["--identifier", target] if kind == "identity" else ["--segment", target]
        v, ok, _ = readback(plan, opt)
        if not (ok and typed_equal(v, want)):
            stop("DRIFT", f"the canary override for {target} no longer holds the planned value. Nothing written.")
    plan["phase"] = "writing"  # if the process dies mid-write, `fcc rollback` can still recover
    save(os.path.join(d, "plan.json"), plan)
    p = write_value(plan)
    if p.returncode != 0:
        live, okl, _ = readback(plan)
        plan["phase"] = "writing" if okl and typed_equal(live, want) else "canary_ok"
        save(os.path.join(d, "plan.json"), plan)
        path = record(plan, "FAILED", [f"environment write failed: {err(p)}; canary left in place"])
        stop("FAILED", f"environment write failed: {err(p)}. Canary left in place. Record: {path}")
    v, ok, _ = readback(plan)
    if not (ok and typed_equal(v, want)):
        good, why = restore_before(plan)
        if good and plan["canary"] != "none":
            pd = cli(["flag", "delete", flag] + opt + ["--yes"], ctx)
            why += "; canary " + ("removed" if pd.returncode == 0 else "NOT removed: " + err(pd))
            if pd.returncode == 0 and os.path.exists(os.path.join(d, "pending.json")):
                os.remove(os.path.join(d, "pending.json"))
        plan["phase"] = "rolled_back" if good else "restore_failed"
        plan["live_after"] = v
        save(os.path.join(d, "plan.json"), plan)
        path = record(plan, "ROLLED_BACK" if good else "FAILED",
                      [f"read-back mismatch ({short(v, 60)}); auto-restore: {why}"])
        stop("ROLLED_BACK" if good else "FAILED", f"read-back mismatch; auto-restore {why}. Record: {path}")
    lines = [f"ran: flagsmith flag update {flag} --value=<proposed.txt> --type {plan['fs_type']} --yes",
             "Admin read-back: environment value matches (type checked)"]
    ok_e, got, secs = poll_eval(plan, None, want)
    lines.append(f"eval (no identity): {'new value after %ss' % secs if ok_e else 'still propagating after %ss' % secs}")
    if plan["canary"] != "none":
        p = cli(["flag", "delete", flag] + opt + ["--yes"], ctx)
        lines.append(f"canary override for {target}: {'removed' if p.returncode == 0 else 'NOT removed: ' + err(p)}")
        if p.returncode == 0 and os.path.exists(os.path.join(d, "pending.json")):
            os.remove(os.path.join(d, "pending.json"))
    masks = [seg_name(o) for o in st.get("_segments") or [] if not plan["canary"].endswith(":" + seg_name(o))]
    if masks:
        lines.append(f"still masked by segment override(s): {', '.join(masks)}")
    lines += audit_lines(ctx)
    plan["phase"] = "applied"
    plan["after_fp"] = None
    save(os.path.join(d, "plan.json"), plan)
    status = "APPLIED" if ok_e else "APPLIED_PENDING_PROPAGATION"
    path = record(plan, status, lines)
    b, a = as_json_doc(plan["before"]["value"]), as_json_doc(plan["proposed"])
    change = "; ".join(json_diff(b if b is not None else plan["before"]["value"], a if a is not None else want, limit=3))
    out(f"{status}  {flag} in {ctx['env']}: {change}")
    for l in lines:
        out(f"  {l}")
    out(f"  record   {path}", f"  undo     fcc rollback {flag}")


# ---------------------------------------------------------------- rollback
def cmd_rollback(args):
    d = fdir(args.flag)
    src = os.path.join(d, "plans", args.plan + ".json") if args.plan else os.path.join(d, "plan.json")
    plan = load(src)
    if not plan:
        stop("BLOCKED", "no plan found for this flag")
    pending = load(os.path.join(d, "pending.json"))
    if pending and pending.get("plan") != plan["id"]:
        pending = None  # a canary from a different plan is not ours to remove here
    ctx, flag = plan["ctx"], plan["flag"]
    env_touched = plan["phase"] in ("applied", "restore_failed", "writing")
    if not pending and not env_touched:
        stop("OK", f"nothing to roll back for plan {plan['id']} (phase {plan['phase']})", 0)
    plan["expires"]["rollback"] = plan.get("expires", {}).get("rollback") or 0
    if not args.code:
        plan["expires"]["rollback"] = now() + CODE_TTL
        save(src, plan)
        out(f"ROLLBACK PLAN {plan['id']}  {flag} in {ctx['env']}")
        if pending:
            out(f"  remove canary  {canary_undo(flag, pending['canary'], ctx)}")
        if env_touched:
            out(f"  restore        {short(plan['before']['value'], 70)}  [{fs_type(plan['before']['value'])}]")
            out("  only if the live value still equals the value fcc applied (drift check)")
        out(f"Reply APPROVE {code_for(plan, 'rollback')} to roll back (expires {hhmm(plan['expires']['rollback'])}).")
        return
    if args.code != code_for(plan, "rollback") or now() > plan["expires"]["rollback"]:
        stop("BLOCKED", "rollback code invalid or expired; run `fcc rollback <flag>` for a new one")
    plan.setdefault("approvals", []).append({"phase": "rollback", "code": args.code, "at": now()})
    lines = []
    if pending:
        kind, target = pending["canary"].split(":", 1)
        opt = ["--identifier", target] if kind == "identity" else ["--segment", target]
        p = cli(["flag", "delete", flag] + opt + ["--yes"], ctx)
        lines.append(f"canary {target}: {'removed' if p.returncode == 0 else 'NOT removed: ' + err(p)}")
        if p.returncode == 0:
            os.remove(os.path.join(d, "pending.json"))
    if env_touched:
        v, ok, p = readback(plan)
        if plan["phase"] == "writing" and ok and typed_equal(v, plan["before"]["value"]):
            env_touched = False  # the interrupted write never landed
            lines.append("environment value: unchanged (the interrupted write never landed)")
    if env_touched:
        expected = [plan["proposed_typed"]] + ([plan["live_after"]] if "live_after" in plan else [])
        if not (ok and any(typed_equal(v, e) for e in expected)):
            path = record(plan, "DRIFT", [f"rollback skipped: live value is {short(v, 60)}, not the value fcc applied"])
            stop("DRIFT", f"live value changed since fcc applied it; rollback skipped. Record: {path}")
        good, why = restore_before(plan)
        lines.append(f"environment value: {why}")
        if not good:
            path = record(plan, "FAILED", lines)
            stop("FAILED", f"rollback failed: {why}. Record: {path}")
    plan["phase"] = "rolled_back"
    save(src, plan)
    path = record(plan, "ROLLED_BACK", lines)
    out(f"ROLLED_BACK {flag} in {ctx['env']}", *[f"  {l}" for l in lines], f"  record   {path}")


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(prog="fcc", description=__doc__.split("\n")[0], allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("preflight", "scan", "check", "plan", "apply", "rollback"):
        s = sub.add_parser(name, allow_abbrev=False)
        s.add_argument("flag")
        s.add_argument("--project")
        s.add_argument("--environment")
        if name == "plan":
            s.add_argument("--canary", default="auto")
            s.add_argument("--allow-no-canary", action="store_true")
            s.add_argument("--new-identity", action="store_true", help="allow a canary identity Flagsmith has never seen")
            s.add_argument("--smoke", help="health check run after the canary write; {identity} is replaced")
        if name == "apply":
            s.add_argument("--phase", choices=["canary", "rollout"], required=True)
            s.add_argument("--code", required=True)
            s.add_argument("--renew", action="store_true", help="new phase-2 code after a verified canary (no write)")
        if name == "rollback":
            s.add_argument("--code")
            s.add_argument("--plan", help="roll back an earlier plan id (see config-changes/)")
    raw = list(sys.argv[1:] if argv is None else argv)
    if sum(1 for x in raw if x == "--code" or x.startswith("--code=")) > 1:
        stop("BLOCKED", "--code given more than once")
    a = ap.parse_args(argv)
    {"preflight": cmd_preflight, "scan": cmd_scan, "check": cmd_check, "plan": cmd_plan,
     "apply": cmd_apply, "rollback": cmd_rollback}[a.cmd](a)


if __name__ == "__main__":
    main()
