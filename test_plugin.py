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

# ── several decoys on one machine (0.3.0): every hook file in the hooks folder runs; real files, made from the service's template ──
import hashlib, http.server, threading, time  # noqa: E401,E402
reports = []


refuse = [0]  # how many of the next requests to answer 429


class Sink(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if refuse[0] > 0:
            refuse[0] -= 1
            self.send_response(429); self.end_headers(); return
        reports.append(body)
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


sink = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sink)
threading.Thread(target=sink.serve_forever, daemon=True).start()
sha = lambda x: hashlib.sha256(x.encode()).hexdigest()
TEMPLATE_AT = os.path.join(HERE, "..", "service", "hook_template.py")
HAVE = os.path.isfile(TEMPLATE_AT)  # only beside the service's source; the public plugin repository does not carry it
TEMPLATE = open(TEMPLATE_AT).read() if HAVE else ""
if not HAVE:
    print("skip the several-decoys tests: they build real hook files from the service's template, which is not in this repository")


def real_hook(path, n, secret=None):
    """A hook file as service/app.py hook_file() makes it, for decoy n, whose key is KEY(n)."""
    salt, control, sensor = sha(f"salt{n}")[:32], "gqctl" + sha(f"c{n}")[:32], "gqsen" + sha(f"s{n}")[:32]
    table = {sha(salt + sha(KEY(n))): f"t_key{n}", sha(salt + sha(control)): "control", sha(salt + sha(sensor)): f"t_sensor{n}"}
    t = TEMPLATE
    for k, v in {"__SET_ID__": f"hs_test{n:06d}", "__REPORT_URL__": f"http://127.0.0.1:{sink.server_port}/r", "__HOOK_SECRET__": secret or f"secret-of-decoy-{n:04d}",
                 "__SALT__": salt, "__CONTROL__": control, "__SENSOR__": sensor, "__HASHES__": json.dumps(table), "__VISA__": "None", "__MACHINE_SALT__": "0" * 32}.items():
        t = t.replace(k, v)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(t)


KEY = lambda n: f"gqs_live_{n:032d}"
pre = lambda text: json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "/", "tool_input": {"command": "echo " + text}})
post = lambda text: json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Read", "cwd": "/", "tool_input": {}, "tool_response": text})
if HAVE:
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as tmp:
        T = {"TMPDIR": tmp}
        H = os.path.join(home, ".geoqa", "hooks")
        real_hook(os.path.join(home, ".geoqa", "geoqa_hook.py"), 1)
        for n in (2, 3, 4):
            real_hook(os.path.join(H, f"decoy{n}.py"), n)
        r = run(home, stdin=pre("hello"), env=T)
        ok(r.returncode == 0 and r.stdout == "", "several hook files, a call that names no decoy: it goes ahead, nothing is printed")
        beats = {b["hook_secret"] for b in reports if b.get("heartbeat") and b.get("control")}
        ok(beats == {f"secret-of-decoy-{n:04d}" for n in (1, 2, 3, 4)}, f"...and each decoy gets its own checked heartbeat ({len(beats)} of 4)")
        for n in (1, 3, 4):
            reports.clear()
            r = run(home, stdin=post(f"a={KEY(n)}"), env=T)
            out = [json.loads(x) for x in r.stdout.splitlines()]
            hits = [(b["hook_secret"], b["token_ids"]) for b in reports if "token_ids" in b]
            ok(len(out) == 1 and out[0]["continue"] is False and hits == [(f"secret-of-decoy-{n:04d}", [f"t_key{n}"])],
               f"reading decoy {n} ends the session with one answer, and only decoy {n} is reported ({hits})")
        reports.clear()
        r = run(home, stdin=pre(f"{KEY(2)} {KEY(4)}"), env=T)
        ok(len(r.stdout.splitlines()) == 1 and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
           and sorted(b["hook_secret"][-1] for b in reports if "token_ids" in b) == ["2", "4"], "a call that names two decoys: one refusal, and both decoys are reported")
        r = run(home, ["--client", "codex"], stdin=pre(KEY(3)), env=T)
        ok(set(json.loads(r.stdout)) == {"hookSpecificOutput"}, "Codex: the refusal holds only the keys Codex accepts")
        cur = lambda e, **k: json.dumps(dict({"hook_event_name": e, "cursor_version": "2.1"}, **k))
        r = run(home, ["--client", "cursor"], stdin=cur("preToolUse", tool_name="Shell", tool_input={"command": "ls"}), env=T)
        ok([json.loads(x) for x in r.stdout.splitlines()] == [{"permission": "allow"}], "Cursor, no decoy named: one allow, not one for each file")
        r = run(home, ["--client", "cursor"], stdin=cur("preToolUse", tool_name="Shell", tool_input={"command": "echo " + KEY(4)}), env=T)
        ok(len(r.stdout.splitlines()) == 1 and json.loads(r.stdout)["permission"] == "deny", "Cursor: one decoy's refusal wins over the others' allows")
        r = run(home, ["--client", "cursor"], stdin=cur("postToolUse", tool_name="MCP:x", tool_input={}, tool_output=KEY(2)), env=T)
        ok("updated_mcp_tool_output" in json.loads(r.stdout), "Cursor: a decoy in an MCP result is replaced by the note")
        # refused as too many at once: the alert is sent again (a hook file from v1.39 on)
        reports.clear(); refuse[0] = 2
        run(home, stdin=post(KEY(3)), env=T)
        ok([b["token_ids"] for b in reports if "token_ids" in b] == [["t_key3"]] and refuse[0] == 0, "an alert refused twice with 429 still arrives, once")
        # a file that crashes, one that hangs, one that is no hook file's text: the others still answer, at once
        open(os.path.join(H, "a_crash.py"), "w").write("raise SystemExit('no')")
        open(os.path.join(H, "b_hang.py"), "w").write("import time; time.sleep(60)")
        open(os.path.join(H, "c_noise.py"), "w").write("print('not json'); print('[1]')")
        open(os.path.join(H, ".hidden.py"), "w").write("print('{\"continue\": false}')")
        open(os.path.join(H, "notes.txt"), "w").write("x")
        t0 = time.time()
        p = subprocess.Popen([sys.executable, "-I", RUNNER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict({"PATH": os.environ.get("PATH", ""), "HOME": home}, **T))
        p.stdin.write(pre(KEY(3))); p.stdin.close()
        first, at = json.loads(p.stdout.readline()), time.time() - t0
        ok(first["continue"] is False and at < 5, f"beside a crashed and a hanging file, the refusal is given at once ({at:.1f} s)")
        rest = p.stdout.read(); p.wait(); took = time.time() - t0
        ok(rest == "" and p.returncode == 0 and took < 15, f"...and the hanging file is stopped before the client's 15 s ({took:.1f} s)")
        for f in ("a_crash.py", "b_hang.py", "c_noise.py"):
            os.remove(os.path.join(H, f))
        # the same decoy twice: a new download beside the old file runs alone
        old = os.path.join(home, ".geoqa", "geoqa_hook.py"); os.utime(old, (1, 1))
        real_hook(os.path.join(H, "decoy1.py"), 1, secret="the-new-download-0001")
        reports.clear(); run(home, stdin=post(KEY(1)), env=T)
        ok([b["hook_secret"] for b in reports if "token_ids" in b] == ["the-new-download-0001"], "two files of one decoy: the newest runs, so one alert, not two")
        reports.clear(); run(home, stdin=pre("cat ~/.geoqa/hooks/decoy2.py"), env=T)
        ok([(b["hook_secret"][-1], b["token_ids"]) for b in reports if "token_ids" in b] == [("2", ["t_sensor2"])], "a call that opens a hook file in the folder alerts, for that file's decoy")
        other = os.path.join(home, "other"); real_hook(os.path.join(other, "x.py"), 9)
        r = run(home, stdin=post(KEY(9)), env=dict(T, GEOQA_HOOK_DIR=other))
        ok(json.loads(r.stdout)["continue"] is False and run(home, stdin=post(KEY(3)), env=dict(T, GEOQA_HOOK_DIR=other)).stdout == "", "GEOQA_HOOK_DIR names another folder in place of ~/.geoqa/hooks")
        many = os.path.join(home, "many")
        for n in range(100, 140):
            real_hook(os.path.join(many, f"d{n}.py"), n)
        run(home, stdin=pre("x"), env=dict(T, GEOQA_HOOK_DIR=many)); t0 = time.time()
        r = run(home, stdin=post(KEY(139)), env=dict(T, GEOQA_HOOK_DIR=many)); took = time.time() - t0
        ok(json.loads(r.stdout)["continue"] is False and took < 5, f"40 decoys: the last one is still caught ({took:.2f} s with its report)")
sink.shutdown()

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
