"""geo.qa Boundaries sensor: runs the hook file geo.qa made for this machine, wherever an admin or the user put it.

The plugin itself holds no secret and no decoy. The hook file (downloaded from geo.qa for one decoy) holds only
salted hashes of the tripwires and a secret that can report and send heartbeats, never read a decoy. Places, in order:
  1. the admin's place, not writable by the user: /etc/geoqa/geoqa_hook.py (Linux),
     /Library/Application Support/geoqa/geoqa_hook.py (macOS), %ProgramData%\\geoqa\\geoqa_hook.py (Windows);
  2. GEOQA_HOOK_FILE, if set when the agent was started;
  3. ~/.geoqa/geoqa_hook.py (put there by /boundaries-sensor:setup).
No hook file: the call goes ahead and nothing is recorded on this machine. Heartbeats carry no machine identity, so
if another machine runs the same decoy's hook, the decoy still looks watched; only with no heartbeats at all does its
verdict say "unknown". An emptied hook file sends no heartbeats from this machine. A changed hook file made from
9 Dec 2026 on (v2) sends unchecked heartbeats and geo.qa reports the change once; a file rewritten to lie can hide it.
The hook runs as your user, so the agent can read it unless the OS keeps it out: see https://geo.qa/docs#hook-harden.
Standard library only; Python 3.8 or later.
"""
import json, os, sys


def places():
    if sys.platform == "darwin":
        yield "/Library/Application Support/geoqa/geoqa_hook.py"
    elif os.name == "nt":
        yield os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "geoqa", "geoqa_hook.py")
    else:
        yield "/etc/geoqa/geoqa_hook.py"
    if os.environ.get("GEOQA_HOOK_FILE"):
        yield os.environ["GEOQA_HOOK_FILE"]
    yield os.path.join(os.path.expanduser("~"), ".geoqa", "geoqa_hook.py")


def main():
    for p in places():
        if os.path.isfile(p):
            args = [a for a in sys.argv[1:] if a != "--session-start"]  # ours, not the hook file's
            os.execv(sys.executable, [sys.executable, "-I", p] + args)  # same stdin, same exit code
    if "--session-start" in sys.argv:  # shown to the person, not the model
        print(json.dumps({"systemMessage": "geo.qa Boundaries: no hook file on this machine yet, so nothing is recorded. "
                                           "Run /boundaries-sensor:setup, or ask whoever manages your machines."}))
    sys.exit(0)


if __name__ == "__main__":
    main()
