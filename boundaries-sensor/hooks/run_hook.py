"""geo.qa Boundaries sensor: runs the hook files geo.qa made for this machine, wherever an admin or the user put them.

The plugin itself holds no secret and no decoy. The hook file (downloaded from geo.qa for one decoy) holds only
salted hashes of the tripwires and a secret that can report and send heartbeats, never read a decoy. Places, in order:
  1. the admin's place, not writable by the user: /etc/geoqa/geoqa_hook.py (Linux),
     /Library/Application Support/geoqa/geoqa_hook.py (macOS), %ProgramData%\\geoqa\\geoqa_hook.py (Windows);
  2. GEOQA_HOOK_FILE, if set when the agent was started;
  3. ~/.geoqa/geoqa_hook.py (put there by /boundaries-sensor:setup).
The first of these that exists runs. One hook file watches one decoy, so for several decoys (0.3.0) every *.py file in these
folders runs too: hooks/ beside the admin's file above, and ~/.geoqa/hooks/ (or the folder GEOQA_HOOK_DIR names). They run
side by side on each call; when one refuses the call, that answer is given at once. Two files of one decoy run as one: the
admin's, else the newest.
No hook file: the call goes ahead and nothing is recorded on this machine. Hook files made from 10 Dec 2026 on (v3)
send a salted id of this machine with each heartbeat (never its name, a user name or a path), so geo.qa can tell
which machines send them; a machine with no hook file sends none. Older hook files send no machine id: if another
machine runs the same decoy's hook, the decoy still looks watched. An emptied hook file sends no heartbeats from this
machine. A changed hook file made from 9 Dec 2026 on (v2) sends unchecked heartbeats and geo.qa reports the change
once; a file rewritten to lie can hide it.
The hook runs as your user, so the agent can read it unless the OS keeps it out: see https://geo.qa/docs#hook-harden.
Claude Code runs this from hooks/hooks.json; Cursor from hooks/cursor-hooks.json, with --client cursor. Cursor blocks
a permission hook's call on a reply outside its schema, so with no hook file this answers Cursor in its own schema.
Standard library only; Python 3.8 or later.
"""
import json, os, queue, re, subprocess, sys, threading, time

# Cursor's events and the reply that lets each through (its docs, read 2026-12-09: https://cursor.com/docs/agent/hooks)
CURSOR_ALLOW = {"preToolUse": {"permission": "allow"}, "beforeShellExecution": {"permission": "allow"},
                "beforeMCPExecution": {"permission": "allow"}, "beforeReadFile": {"permission": "allow"},
                "beforeSubmitPrompt": {"continue": True}}
CURSOR_QUIET = ("postToolUse", "afterShellExecution", "afterMCPExecution", "afterFileEdit", "sessionStart", "sessionEnd", "stop")


WAIT_S = 12  # for all hook files together; the client gives this file 15 s
ATONCE = 16  # hook files running at one time


def admin_dir():
    if sys.platform == "darwin":
        return "/Library/Application Support/geoqa"
    if os.name == "nt":
        return os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "geoqa")
    return "/etc/geoqa"


def places():
    yield os.path.join(admin_dir(), "geoqa_hook.py")
    if os.environ.get("GEOQA_HOOK_FILE"):
        yield os.environ["GEOQA_HOOK_FILE"]
    yield os.path.join(os.path.expanduser("~"), ".geoqa", "geoqa_hook.py")


def folder(d):
    try:
        return [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith(".py") and not n.startswith(".")]
    except OSError:
        return []


def decoy_of(p):
    """The decoy a hook file is for (its SET_ID line); the path itself when it cannot be read, so the file still runs."""
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            m = re.search(r'^SET_ID = "(hs_[A-Za-z0-9]+)"', f.read(200000), re.M)
        return m.group(1) if m else os.path.realpath(p)
    except OSError:
        return os.path.realpath(p)


def hook_files():
    first = next((p for p in places() if os.path.isfile(p)), None)
    admin = folder(os.path.join(admin_dir(), "hooks"))
    mine = folder(os.environ.get("GEOQA_HOOK_DIR") or os.path.join(os.path.expanduser("~"), ".geoqa", "hooks"))
    every = [p for p in ([first] if first else []) + admin + mine if os.path.isfile(p)]
    if len(every) < 2:
        return every
    best = {}
    for p in every:
        try:
            rank = (p.startswith(admin_dir() + os.sep), os.path.getmtime(p))
        except OSError:
            continue
        k = decoy_of(p)
        if k not in best or rank > best[k][0]:
            best[k] = (rank, p)
    return [p for p in every if p in {b[1] for b in best.values()}]


def refuses(out, is_cursor):
    """A hook file's answer that is a hit. Claude Code and Codex get an answer only on a hit; Cursor gets one every time."""
    if not is_cursor:
        return bool(out)
    return (out.get("permission") == "deny" or out.get("continue") is False
            or "additional_context" in out or "updated_mcp_tool_output" in out)


def run_all(files, args, data, is_cursor):
    """Every hook file on the same event. The first refusal is printed as soon as it is made; the other files still run to
    their end, so each decoy's own alert and heartbeat are sent. A file that fails or hangs lets the call through, as one
    file alone does. The quiet answer (Cursor's) waits for all of them. Returns False when no file gave any answer."""
    todo, said, end = queue.Queue(), queue.Queue(), time.monotonic() + WAIT_S
    for p in files:
        todo.put(p)

    def work():
        while True:
            try:
                p = todo.get_nowait()
            except queue.Empty:
                return
            try:
                c = subprocess.Popen([sys.executable, "-I", p] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                kill = threading.Timer(max(0.1, end - time.monotonic()), c.kill)
                kill.daemon = True
                kill.start()
                try:
                    c.stdin.write(data)
                    c.stdin.close()
                except OSError:  # it ended without reading the event
                    pass
                for line in c.stdout:  # the answer comes before the report, so it is passed on before the file ends
                    try:
                        out = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(out, dict):
                        said.put(out)
                c.wait()
                kill.cancel()
            except Exception:  # noqa: BLE001  one file's failure is not the others'
                pass
            finally:
                said.put(None)

    for _ in range(min(ATONCE, len(files))):
        threading.Thread(target=work, daemon=True).start()
    left, quiet, answered = len(files), None, False
    while left:
        try:
            out = said.get(timeout=max(0.1, end + 1 - time.monotonic()))
        except queue.Empty:
            break
        if out is None:
            left -= 1
        elif refuses(out, is_cursor):
            if not answered:
                answered = True
                print(json.dumps(out), flush=True)
        else:
            quiet = out
    if not answered and quiet is not None:
        answered = True
        print(json.dumps(quiet), flush=True)
    return answered


def cursor(argv, ev):
    return "--client=cursor" in argv or any(a == "--client" and argv[i + 1:i + 2] == ["cursor"] for i, a in enumerate(argv)) \
        or "cursor_version" in ev


def main():
    files = hook_files()
    args = [a for a in sys.argv[1:] if a != "--session-start"]  # ours, not the hook file's
    if len(files) == 1:
        os.execv(sys.executable, [sys.executable, "-I", files[0]] + args)  # same stdin, same exit code
    data = sys.stdin.buffer.read()
    try:
        ev = json.loads(data)
        ev = ev if isinstance(ev, dict) else {}
    except Exception:  # noqa: BLE001
        ev = {}
    if files and (run_all(files, args, data, cursor(sys.argv[1:], ev)) or not cursor(sys.argv[1:], ev)):
        sys.exit(0)
    if cursor(sys.argv[1:], ev):  # no hook file (or none answered) in Cursor: the reply that lets the call through, in Cursor's schema
        name = ev.get("hook_event_name")
        if name in CURSOR_ALLOW:
            print(json.dumps(CURSOR_ALLOW[name]))
        elif name in CURSOR_QUIET or "--session-start" in sys.argv:
            print("{}")
        sys.exit(0)
    if "--session-start" in sys.argv:  # shown to the person, not the model
        print(json.dumps({"systemMessage": "geo.qa Boundaries: no hook file on this machine yet, so nothing is recorded. "
                                           "Run /boundaries-sensor:setup, or ask whoever manages your machines."}))
    sys.exit(0)


if __name__ == "__main__":
    main()
