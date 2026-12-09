"""geo.qa Boundaries console: an MCP server (stdio) for the people who run the decoys, not for the agents they watch.

It holds a workspace key (GEOQA_WORKSPACE_KEY), so install it only where no watched agent runs: whoever holds the key
can read the decoys. Even so, no tool returns a tripwire's value, place, path, private link or heartbeat address: a
model's conversation is not a place for them. Tools give alerts (when, which kind of decoy, which client, from where),
counts, and signed verdicts that verify offline. Planting and seeing the decoys themselves is done on geo.qa.

Standard library only; Python 3.8 or later. GEOQA_BASE (default https://geo.qa) is for a self-hosted service.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

BASE = (os.environ.get("GEOQA_BASE") or "https://geo.qa").rstrip("/")
KEY = os.environ.get("GEOQA_WORKSPACE_KEY", "").strip()
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
UA = "geoqa-boundaries-console/0.1"


class Refused(Exception):
    pass


def api(path, params=None, method="GET"):
    if not KEY:
        raise Refused("No workspace key: set it in the plugin's settings (a key from My decoys > Workspace keys).")
    url = f"{BASE}/api/ht/v1/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, method=method, headers={"X-Workspace-Key": KEY, "User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}"), r.headers
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b"{}").get("message")
        except Exception:
            msg = None
        raise Refused(f"geo.qa answered {e.code}: {msg or e.reason}")
    except urllib.error.URLError as e:
        raise Refused(f"geo.qa could not be reached: {e.reason}")


def alert_view(t):
    """One alert without anything a watched agent could use: no path, no referer, no token id, no record bytes."""
    w, h = t.get("where") or {}, t.get("who") or {}
    return {"n": t.get("n"), "time": t.get("t"), "last": t.get("last_t"), "repeats": t.get("repeats"), "via": t.get("via"),
            # the kind, never the label: a place's label is its name and code, which are in the planted copy (review R1)
            "decoy_kind": (t.get("token") or {}).get("kind"), "client": t.get("ua"), "address": t.get("ip"),
            "network": w.get("asn_org") or w.get("org"), "place": ", ".join(x for x in (w.get("city"), w.get("country")) if x) or None,
            "client_kind": h.get("kind"), "client_name": h.get("name") or None,
            "anchored": bool(t.get("anchor")) and (t.get("anchor") or {}).get("status")}


def overview(_):
    v, _h = api("workspace")
    ws = v.get("workspace") or {}
    return {"workspace": {k: ws.get(k) for k in ("id", "plan", "active", "paid_until", "seats", "active_sets", "limit", "history_days")},
            "usage": ws.get("usage"),
            "decoys": [{"set_id": s["set_id"], "label": s.get("label"), "created": s.get("created"), "alerts": s.get("trips"),
                        "last_alert": s.get("last_trip")} for s in v.get("sets") or []],
            "note": "Places, keys and links of the decoys are not shown here; open My decoys on geo.qa to see or plant them."}


def alerts(a):
    sid = str(a.get("set_id") or "")
    if not sid.startswith("hs_"):
        raise Refused("set_id is a decoy's id from boundaries_overview, like hs_abc123.")
    n = max(1, min(int(a.get("limit") or 20), 100))
    v, _h = api("manage", {"set": sid})
    s = v.get("set") or {}
    hb = s.get("heartbeat") or {}
    return {"decoy": {"set_id": s.get("set_id"), "label": s.get("label"), "kind": s.get("kind"), "hook_files": s.get("hooks"),
                      "last_heartbeat": hb.get("last"), "heartbeat_checked": hb.get("checked"), "overflow": s.get("overflow")},
            "alerts": [alert_view(t) for t in (v.get("trips") or [])[:n]],
            "note": "Newest first. Each alert is signed by geo.qa; the signed record is on the decoy's page and in its export."}


def verdict(a):
    since, until = str(a.get("since") or ""), str(a.get("until") or "")
    if not since:
        raise Refused("since is required: an ISO 8601 time such as 2026-12-08T00:00:00Z.")
    q = {"since": since, **({"until": until} if until else {})}
    sid = str(a.get("set_id") or "")
    v, _h = api(f"manage/verdict", dict(q, set=sid)) if sid else api("workspace/verdict", q)
    body = json.loads(v["verdict"]) if isinstance(v.get("verdict"), str) else v.get("verdict")
    # a decoy's tripped verdict names the tripwires crossed (token_ids), and signed text cannot be cut: it stays on geo.qa
    hide = bool((body or {}).get("token_ids"))
    return {"scope": (body or {}).get("scope"), "clean": (body or {}).get("clean"), "since": (body or {}).get("since"),
            "until": (body or {}).get("until"), "armed": (body or {}).get("armed"),
            "signed": None if hide else {"verdict": v.get("verdict"), "sig": v.get("sig")},
            "check_offline": ("This verdict names which tripwire was crossed, so its signed copy is on the decoy's page on geo.qa, "
                              "not here. A verdict for the whole workspace comes here signed." if hide else
                              "Save signed as verdict.json, then: python3 geoqa_verify.py verdict.json (geoqa_verify.py from https://geo.qa/geoqa_verify.py)"),
            "what_it_means": "clean: no decoy was crossed and the watchers were armed the whole window. tripped: at least one alert "
                             "(or a reset or overflow) in the window. unknown: no alert, but the watchers were not seen armed throughout."}


TOOLS = [
    {"name": "boundaries_overview", "title": "Workspace overview",
     "description": "The workspace's plan, this month's use, and its decoys with their alert counts. Shows no decoy's place, key or link.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}, "run": overview},
    {"name": "boundaries_alerts", "title": "Alerts of one decoy",
     "description": "The newest alerts of one decoy: when, which kind of decoy, which client and from where, and whether its watcher is "
                    "sending checked heartbeats. Never the tripwire's value or path.",
     "inputSchema": {"type": "object", "properties": {"set_id": {"type": "string", "description": "The decoy's id (hs_...) from boundaries_overview."},
                                                      "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                     "required": ["set_id"], "additionalProperties": False},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}, "run": alerts},
    {"name": "boundaries_verdict", "title": "Signed verdict for a window",
     "description": "A verdict signed by geo.qa for a time window: clean, tripped or unknown, for one decoy or the whole workspace. "
                    "Each verdict counts against the plan's monthly verdicts. Returns the signed text to check offline.",
     "inputSchema": {"type": "object", "properties": {"since": {"type": "string", "description": "Start, ISO 8601 UTC."},
                                                      "until": {"type": "string", "description": "End, ISO 8601 UTC (default: now)."},
                                                      "set_id": {"type": "string", "description": "One decoy (hs_...); omit for the workspace."}},
                     "required": ["since"], "additionalProperties": False},
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}, "run": verdict},
]


def reply(mid, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": mid}
    msg.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle(m):
    method, mid, p = m.get("method"), m.get("id"), m.get("params") or {}
    if mid is None:  # a notification (initialized, cancelled): nothing to answer
        return
    if method == "initialize":
        want = p.get("protocolVersion")
        return reply(mid, {"protocolVersion": want if want in VERSIONS else VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": "geoqa-boundaries-console", "title": "geo.qa Boundaries console", "version": "0.1.0"},
                           "instructions": "Read alerts and signed verdicts of the workspace's decoys. No tool shows where a decoy is."})
    if method == "ping":
        return reply(mid, {})
    if method == "tools/list":
        return reply(mid, {"tools": [{k: v for k, v in t.items() if k != "run"} for t in TOOLS]})
    if method == "tools/call":
        tool = next((t for t in TOOLS if t["name"] == p.get("name")), None)
        if not tool:
            return reply(mid, error={"code": -32602, "message": f"Unknown tool: {p.get('name')}"})
        try:
            out = tool["run"](p.get("arguments") or {})
            return reply(mid, {"content": [{"type": "text", "text": json.dumps(out, indent=1)}], "structuredContent": out, "isError": False})
        except Refused as e:
            return reply(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
        except (ValueError, TypeError) as e:
            return reply(mid, {"content": [{"type": "text", "text": f"Bad arguments: {e}"}], "isError": True})
    return reply(mid, error={"code": -32601, "message": f"Method not found: {method}"})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            reply(None, error={"code": -32700, "message": "Parse error"})
            continue
        for one in (m if isinstance(m, list) else [m]):
            if isinstance(one, dict):
                handle(one)


if __name__ == "__main__":
    main()
