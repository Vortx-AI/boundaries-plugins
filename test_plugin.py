"""The sensor plugin's hook runner: which hook file it runs, and that it passes the call through unchanged.
Run: python3 -I plugin/test_plugin.py"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "boundaries-sensor", "hooks", "run_hook.py")
results = []


def ok(cond, name):
    results.append(bool(cond))
    print(("ok   " if cond else "FAIL ") + name)


def run(home, args=(), stdin="", env=None):
    e = {"PATH": os.environ.get("PATH", ""), "HOME": home}
    e.update(env or {})
    return subprocess.run([sys.executable, "-I", RUNNER, *args], input=stdin, capture_output=True, text=True, env=e, timeout=20)


FAKE = """import json, sys
data = sys.stdin.read()
print(json.dumps({"file": __file__, "argv": sys.argv[1:], "stdin": data}))
sys.exit(2 if "block" in data else 0)
"""

with tempfile.TemporaryDirectory() as home:
    r = run(home, stdin='{"hook_event_name": "PreToolUse"}')
    ok(r.returncode == 0 and r.stdout == "", "no hook file: the call goes ahead and nothing is printed")
    r = run(home, ["--session-start"])
    ok(r.returncode == 0 and "no hook file on this machine" in json.loads(r.stdout)["systemMessage"],
       "no hook file at session start: a note for the person (systemMessage), not for the model")
    os.makedirs(os.path.join(home, ".geoqa"))
    user = os.path.join(home, ".geoqa", "geoqa_hook.py")
    open(user, "w").write(FAKE)
    r = run(home, ["--client", "codex"], stdin='{"tool_name": "Bash"}')
    out = json.loads(r.stdout)
    ok(r.returncode == 0 and out["file"] == user and out["argv"] == ["--client", "codex"] and out["stdin"] == '{"tool_name": "Bash"}',
       "the user's hook file runs with the same arguments and the same input")
    r = run(home, ["--session-start"], stdin="{}")
    ok(json.loads(r.stdout)["argv"] == [], "the runner's own --session-start flag is not passed to the hook file")
    r = run(home, stdin='{"tool_input": "block me"}')
    ok(r.returncode == 2, "the hook file's exit code comes back unchanged (2 stops the call)")
    other = os.path.join(home, "elsewhere.py")
    open(other, "w").write(FAKE)
    r = run(home, stdin="{}", env={"GEOQA_HOOK_FILE": other})
    ok(json.loads(r.stdout)["file"] == other, "GEOQA_HOOK_FILE comes before the user's copy")
    system = {"darwin": "/Library/Application Support/geoqa/geoqa_hook.py"}.get(sys.platform, "/etc/geoqa/geoqa_hook.py")
    ok(not os.path.exists(system) or json.loads(run(home, stdin="{}").stdout)["file"] == system,
       "the admin's copy, when there is one, comes first (none on this host)" if not os.path.exists(system) else "the admin's copy comes first")

# ── Cursor (its hook docs read 2026-12-09: https://cursor.com/docs/agent/hooks) ──
j = lambda t: json.loads(t) if t.strip() else None
with tempfile.TemporaryDirectory() as home:
    want = {"preToolUse": {"permission": "allow"}, "beforeReadFile": {"permission": "allow"}, "beforeShellExecution": {"permission": "allow"},
            "beforeMCPExecution": {"permission": "allow"}, "beforeSubmitPrompt": {"continue": True}, "postToolUse": {}, "afterFileEdit": {}, "stop": {}}
    got = {e: run(home, ["--client", "cursor"], stdin=json.dumps({"hook_event_name": e})) for e in want}
    ok(all(r.returncode == 0 and r.stdout.strip() and j(r.stdout) == want[e] for e, r in got.items()),
       "no hook file in Cursor: each call gets the reply that lets it through, in only the keys Cursor documents for it")
    r = run(home, ["--client", "cursor", "--session-start"], stdin=json.dumps({"hook_event_name": "sessionStart"}))
    ok(r.returncode == 0 and j(r.stdout) == {}, "no hook file at Cursor's session start: {} (Cursor has no field for a note to the person)")
    r = run(home, stdin=json.dumps({"hook_event_name": "preToolUse", "cursor_version": "2.1.0"}))
    ok(r.returncode == 0 and j(r.stdout) == {"permission": "allow"}, "no hook file and no --client: an event with cursor_version is answered as Cursor")
    os.makedirs(os.path.join(home, ".geoqa"))
    open(os.path.join(home, ".geoqa", "geoqa_hook.py"), "w").write(FAKE)
    r = run(home, ["--client", "cursor", "--session-start"], stdin='{"hook_event_name": "sessionStart"}')
    out = j(r.stdout) or {}
    ok(out.get("argv") == ["--client", "cursor"] and out.get("stdin") == '{"hook_event_name": "sessionStart"}', "in Cursor the hook file gets --client cursor and the same input")
cur = json.load(open(os.path.join(HERE, "boundaries-sensor", "hooks", "cursor-hooks.json")))["hooks"]
ok(set(cur) == {"preToolUse", "postToolUse", "beforeReadFile", "afterFileEdit", "beforeSubmitPrompt", "sessionStart", "stop"}
   and all(len(v) == 1 and '"${CURSOR_PLUGIN_ROOT}/hooks/run_hook.py" --client cursor' in v[0]["command"] and set(v[0]) == {"command", "timeout"} for v in cur.values())
   and cur["sessionStart"][0]["command"].endswith("--session-start"),
   "the Cursor hooks file hooks the events the hook file's install note names, each through the runner with --client cursor")
man = {k: json.load(open(os.path.join(HERE, "boundaries-sensor", d, "plugin.json"))) for k, d in (("claude", ".claude-plugin"), ("cursor", ".cursor-plugin"))}
ok(man["cursor"]["name"] == man["claude"]["name"] == "boundaries-sensor" and man["cursor"]["version"] == man["claude"]["version"]
   and man["cursor"]["hooks"] == "hooks/cursor-hooks.json" and "prevent" not in json.dumps(man).lower(),
   "the Cursor manifest names the same plugin and version, and points at the Cursor hooks file (hooks/hooks.json is Claude Code's format)")
hooks = json.load(open(os.path.join(HERE, "boundaries-sensor", "hooks", "hooks.json")))["hooks"]
ok(set(hooks) == {"PreToolUse", "PostToolUse", "SessionStart", "Stop"}
   and all("${CLAUDE_PLUGIN_ROOT}/hooks/run_hook.py" in h["hooks"][0]["command"] for v in hooks.values() for h in v),
   "the plugin hooks the same four events the hook file asks for, through the runner")
plugin_text = "".join(open(os.path.join(dp, f), errors="replace").read() for dp, _, fs in os.walk(os.path.join(HERE, "boundaries-sensor")) for f in fs)
ok("gqs_" not in plugin_text and "HOOK_SECRET =" not in plugin_text and "X-Workspace-Key:" not in plugin_text,
   "the plugin carries no secret, no workspace key and no decoy")
# ── the console: what reaches the model ──
import http.server, threading
SECRET_BITS = ["gqs_live_SECRETKEY", "/vault/mcp/SECRETID", "https://geo.qa/api/ht/v1/heartbeat/HBSECRET", "https://ref.example/SECRET",
               "RECORDBYTES", "t_SECRETTOKEN", "52.13,-0.12", "SP-4821", "t_PLACETOKEN"]
SEEN = {}


class Stub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN["key"], SEEN["path"] = self.headers.get("X-Workspace-Key"), self.path
        if self.path.startswith("/api/ht/v1/workspace?") or self.path == "/api/ht/v1/workspace":
            body = {"workspace": {"id": "ws_1", "plan": "team", "active": True, "seats": 3, "usage": {"alerts": {"used": 2}}},
                    "sets": [{"set_id": "hs_a", "label": "CI box", "created": "2026-12-01T00:00:00Z", "trips": 2, "last_trip": "2026-12-08T10:00:00Z"}],
                    "estate": [{"set_id": "hs_a", "places": [[52.13, -0.12]]}]}
        elif self.path.startswith("/api/ht/v1/manage?set=hs_a"):
            body = {"set": {"set_id": "hs_a", "label": "CI box", "kind": "mixed", "hooks": 1, "overflow": 0, "webhook": "https://hooks.example/x",
                            "heartbeat": {"url": SECRET_BITS[2], "last": "2026-12-08T10:01:00Z", "checked": True},
                            "tokens": {"key": {"value": SECRET_BITS[0]}, "mcp": {"url": "https://geo.qa" + SECRET_BITS[1]}}},
                    "trips": [{"n": 7, "t": "2026-12-08T10:00:00Z", "via": "mcp", "token": {"id": SECRET_BITS[5], "kind": "mcp", "label": "Decoy MCP server"},
                               "ip": "203.0.113.9", "ua": "python-httpx/0.27", "method": "POST", "path": SECRET_BITS[1], "referer": SECRET_BITS[3],
                               "where": {"city": "Leeds", "country": "GB", "org": "ExampleNet", "lat": 52.13, "lon": -0.12},
                               "who": {"kind": "ai-agent", "name": "agent"}, "record": SECRET_BITS[4], "sig": "c2ln", "anchor": {"status": "anchored"},
                               "repeats": 0, "last_t": "2026-12-08T10:00:00Z"},
                              {"n": 6, "t": "2026-12-08T09:00:00Z", "via": "place", "token": {"id": SECRET_BITS[8], "kind": "place",
                               "label": "Survey point " + SECRET_BITS[7]}, "ip": "203.0.113.8", "ua": "curl/8", "where": {}, "who": {},
                               "repeats": 0, "last_t": "2026-12-08T09:00:00Z"}]}
        elif self.path.startswith("/api/ht/v1/manage/verdict?"):
            body = {"verdict": json.dumps({"v": 4, "type": "scope-verdict", "scope": "tripped", "clean": False, "since": "a", "until": "b",
                                           "token_ids": [SECRET_BITS[5], SECRET_BITS[8]], "armed": {"armed": True}}), "sig": "c2ln"}
        elif self.path.startswith("/api/ht/v1/workspace/verdict?"):
            body = {"verdict": json.dumps({"v": 4, "type": "estate-verdict", "scope": "tripped", "clean": False, "since": "a", "until": "b",
                                           "armed": {"armed": True}}), "sig": "c2ln"}
        else:
            self.send_response(404); self.end_headers(); self.wfile.write(b'{"message": "Not found."}'); return
        out = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SERVER = os.path.join(HERE, "boundaries-console", "server", "boundaries_mcp.py")


def mcp(msgs, key="gqw_testkey"):
    env = {"PATH": os.environ.get("PATH", ""), "GEOQA_BASE": f"http://127.0.0.1:{srv.server_address[1]}"}
    if key:
        env["GEOQA_WORKSPACE_KEY"] = key
    r = subprocess.run([sys.executable, "-I", SERVER], input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, env=env, timeout=30)
    return [json.loads(x) for x in r.stdout.splitlines() if x.strip()]


init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
call_ = lambda i, name, args: {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
out = mcp([init, {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
           call_(3, "boundaries_overview", {}), call_(4, "boundaries_alerts", {"set_id": "hs_a"}),
           call_(5, "boundaries_verdict", {"since": "2026-12-08T00:00:00Z"}),
           call_(6, "boundaries_verdict", {"since": "2026-12-08T00:00:00Z", "set_id": "hs_a"})])
ok(len(out) == 6 and out[0]["result"]["protocolVersion"] == "2025-06-18", "the console answers initialize in the client's version, and not the notification")
tools = out[1]["result"]["tools"]
ok({t["name"] for t in tools} == {"boundaries_overview", "boundaries_alerts", "boundaries_verdict"}
   and all(isinstance(t["annotations"].get(k), bool) for t in tools for k in ("readOnlyHint", "destructiveHint", "openWorldHint"))
   and all(t.get("title") and len(t["name"]) <= 64 for t in tools),
   "every tool has a title and explicit read-only, destructive and open-world hints")
text = json.dumps(out[2:])
ok(SEEN.get("key") == "gqw_testkey" and not any(b in text for b in SECRET_BITS) and "hooks.example" not in text,
   "no tool passes on a tripwire value, path, link, heartbeat address, token id, place coordinates, referer or record")
al = out[3]["result"]["structuredContent"]["alerts"][0]
ok(al["decoy_kind"] == "mcp" and out[3]["result"]["structuredContent"]["alerts"][1]["decoy_kind"] == "place" and al["client"] == "python-httpx/0.27" and al["place"] == "Leeds, GB" and al["network"] == "ExampleNet",
   "an alert still says which kind of decoy, which client, and from where")
vd = out[4]["result"]["structuredContent"]
ok(vd["scope"] == "tripped" and vd["signed"]["sig"] == "c2ln" and "geoqa_verify.py verdict.json" in vd["check_offline"], "a verdict comes back signed, with the offline check")
v1 = out[5]["result"]["structuredContent"]
ok(v1["scope"] == "tripped" and v1["signed"] is None and "decoy's page" in v1["check_offline"],
   "a decoy's tripped verdict names its tripwires, so its signed copy stays on geo.qa (review R1)")
nokey = mcp([init, call_(2, "boundaries_overview", {})], key="")
ok(nokey[1]["result"]["isError"] is True and "workspace key" in nokey[1]["result"]["content"][0]["text"], "with no key the tool says what to set, as a tool error")
bad = mcp([init, call_(2, "boundaries_alerts", {"set_id": "../../manage"}), {"jsonrpc": "2.0", "id": 3, "method": "nope"}])
ok(bad[1]["result"]["isError"] is True and bad[2]["error"]["code"] == -32601, "a bad decoy id is refused before any request; an unknown method is -32601")
srv.shutdown()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
