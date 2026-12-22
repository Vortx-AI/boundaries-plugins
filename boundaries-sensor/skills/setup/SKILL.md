---
name: setup
description: Check whether geo.qa Boundaries is armed on this machine, and tell the person how to put the hook file in place. Use when the person asks to set up, check or fix the Boundaries sensor, or when the session-start note says no hook file is installed.
disable-model-invocation: true
---

# Set up the geo.qa Boundaries sensor

This plugin runs the hook files geo.qa made for the person's decoys, one file for each decoy, before and after every tool
call. The plugin
holds no secret. The hook file holds salted hashes of the decoy's tripwires and a secret that can only report and send
heartbeats. It cannot read a decoy.

## Rules for you

- Do not ask the person for a decoy's private link, its secret, or a workspace key, and do not download the hook file
  yourself. Whoever holds those can read the decoys this hook watches for. The person downloads the file.
- Do not open, print or edit the hook file. Check only that it is in place (`ls -l` or `test -f`): since 9 Dec 2026 the
  file carries a decoy of its own, so reading it in a session stops the session and alerts the owner.

## 1. Check where it looks

The sensor looks, in this order, for:

1. the admin's copy: `/etc/geoqa/geoqa_hook.py` (Linux), `/Library/Application Support/geoqa/geoqa_hook.py` (macOS),
   `%ProgramData%\geoqa\geoqa_hook.py` (Windows);
2. the file named by `GEOQA_HOOK_FILE`, if it was set when this session started;
3. `~/.geoqa/geoqa_hook.py`.

The first of these that exists runs. For more decoys, it also runs every `.py` file in two folders:

- the admin's: `/etc/geoqa/hooks/` (Linux), `/Library/Application Support/geoqa/hooks/` (macOS),
  `%ProgramData%\geoqa\hooks\` (Windows);
- `~/.geoqa/hooks/`, or the folder `GEOQA_HOOK_DIR` names.

One hook file watches one decoy. Two files of the same decoy run as one: the admin's, else the newest.

Check which of these exist (for example `ls -l` on each path), and tell the person which are used and how many files that is, so they can compare it with the
number of decoys they planted. If one exists, say the sensor is armed on this machine for those decoys, and that each
decoy's page on geo.qa shows a checked heartbeat within a few minutes of the next tool call.

## 2. If none exists, tell the person how to add one

Give them these steps to do themselves, outside this session:

1. Open the decoy on geo.qa (its private link, or My decoys when signed in), and press **Download geoqa_hook.py**.
   With a terminal instead: `curl -s https://geo.qa/api/ht/v1/manage/hook -H "X-Manage-Secret: $DECOY_SECRET" -o geoqa_hook.py`
2. Move it to `~/.geoqa/geoqa_hook.py` (make the folder first: `mkdir -p ~/.geoqa`), and keep it readable only by
   them: `chmod 600 ~/.geoqa/geoqa_hook.py`.
3. For each further decoy, download its own file and save it in `~/.geoqa/hooks/` under any name ending in `.py`, such as
   `vendor.py` (`mkdir -p ~/.geoqa/hooks && chmod 700 ~/.geoqa/hooks`).
4. Start a new session. Each tool call now runs them all.

For many machines, an admin puts the hook files at the admin paths above with their device management tool, and
enables this plugin for everyone in managed settings. One hook file on many machines is one decoy for all of them.
Hook files made from 10 Dec 2026 on send a salted machine id with each heartbeat (never a host name, user name or
path), so geo.qa can tell which machines send them; a machine where the file is missing sends none. Older hook files
send no machine id: download a new one. The docs: https://geo.qa/docs#hook

## What this does not do

- It records nothing on a machine with no hook file in place. The verdict says "unknown" only when no machine sends
  the decoy's heartbeats; another machine running the same decoy's hook keeps it looking watched (a hook file from
  10 Dec 2026 on says which machines those are).
- An emptied hook file sends no heartbeats from that machine. A changed hook file (made from 9 Dec 2026 on) sends
  unchecked heartbeats and geo.qa reports the change once; a file rewritten to lie can hide it.
- Opening, printing or copying the hook file in a session counts as a crossing of the file's own marker. A plain
  `ls -l` or `test -f` of it does not.
- It detects a crossing and ends the call; it does not prevent anything. If the hook fails, it lets the call through.
