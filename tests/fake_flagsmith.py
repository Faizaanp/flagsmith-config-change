#!/usr/bin/env python3
"""A tiny stand-in for the Flagsmith CLI (only what fcc uses), backed by a JSON file in $FAKE_FS_STATE."""
import json
import os
import sys

STATE = os.environ["FAKE_FS_STATE"]
with open(STATE) as fh:
    st = json.load(fh)
args = sys.argv[1:]
clean, i = [], 0
opts = {}
while i < len(args):
    a = args[i]
    if a in ("-p", "-e", "--identifier", "-i", "--segment", "--type", "--identity", "--jq"):
        opts[a] = args[i + 1]
        i += 2
        continue
    if a.startswith("--value="):
        opts["--value"] = a.split("=", 1)[1]
    elif a in ("--no-input", "--json", "--yes", "--identities", "--feature"):
        opts[a] = True
        if a == "--feature":
            opts[a] = args[i + 1]
            i += 1
    else:
        clean.append(a)
    i += 1


def save(obj):
    with open(STATE, "w") as fh:
        json.dump(obj, fh)


def out(obj):
    print(json.dumps(obj))
    sys.exit(0)


def fail(msg):
    sys.stderr.write("Error: " + msg + "\n")
    sys.exit(1)


f = st["flag"]
ident = opts.get("--identifier") or opts.get("-i")
seg = opts.get("--segment")
cmd = clean[:2]
if clean[:2] == ["auth", "status"]:
    sys.exit(0)
if clean[:1] == ["config"]:
    out({"project": {"value": 1}, "environment": {"value": "key-prod", "name": "Production"}, "apiUrl": {"value": "https://fake"}})
if cmd == ["project", "get"]:
    out({"id": 1, "name": "demo"})
if cmd == ["env", "get"]:
    out({"id": 10, "name": "Production", "api_key": "key-prod", "minimum_change_request_approvals": None,
         "use_v2_feature_versioning": False})
if cmd == ["feature", "list"]:
    out([{"name": st["name"]}])
if cmd == ["segment", "list"]:
    out([{"id": 5, "name": "beta-testers"}])
if cmd == ["flag", "list"]:
    if opts.get("--identities"):
        out([{"identifier": k, "enabled": True, "value": v} for k, v in st["identities"].items()])
    out([{"segment": {"id": 5, "name": k}, "enabled": True, "value": v} for k, v in st["segments"].items()])
if cmd == ["flag", "get"]:
    if ident:
        if ident not in st["identities"]:
            fail(f'"{st["name"]}" has no override for identifier "{ident}"')
        out({"feature": st["name"], "identifier": ident, "enabled": True, "value": st["identities"][ident]})
    if seg:
        out({"feature": st["name"], "segment": {"name": seg}, "enabled": True, "value": st["segments"].get(seg)})
    out({"feature": st["name"], "type": "standard", "enabled": f["enabled"], "value": f["value"],
         "segment_overrides": len(st["segments"]), "identity_overrides": len(st["identities"])})


def typed(v, t):
    return int(v) if t == "integer" else (v == "true") if t == "boolean" else v


if cmd == ["flag", "update"]:
    if st.get("fail_writes"):
        fail("simulated API error")
    v = typed(opts["--value"], opts.get("--type", "string"))
    if ident:
        st["identities"][ident] = v
    elif seg:
        st["segments"][seg] = v
    else:
        f["value"] = v
    save(st)
    sys.exit(0)
if cmd == ["flag", "delete"]:
    (st["identities"] if ident else st["segments"]).pop(ident or seg, None)
    save(st)
    sys.exit(0)
if clean[:1] == ["eval"]:
    who = opts.get("--identity")
    v = st["identities"].get(who, f["value"]) if who else f["value"]
    out({"name": st["name"], "enabled": True, "value": v})
if clean[:1] == ["api"]:
    if "identities" in clean[1]:
        out({"results": [{"identifier": k} for k in st.get("known_identities", [])]})
    out({"results": []})
fail("fake CLI: unsupported " + " ".join(args))
