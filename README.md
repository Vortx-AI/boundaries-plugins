# geo.qa Boundaries plugins

Plugins that bring [geo.qa Boundaries](https://geo.qa) into Claude Code (and the sensor into Cursor). Boundaries places
decoys where your agents work. When anything uses one, geo.qa records a signed alert, made outside the agent, that anyone can check offline.

| Plugin | For | Holds |
|---|---|---|
| `boundaries-sensor` | every machine where an agent runs | no secret |
| `boundaries-console` | the people who run the decoys | no key: it signs in with geo.qa |

## Why two plugins

A watched agent runs as the same user as you, so it can read any key on its machine, and use any tool its session
has. Something that can list your decoys would let it find them and step around them. So the sensor carries nothing
that can read a decoy, and the console, which lists your decoys' names, is enabled only where no watched agent runs.

## boundaries-sensor

It runs the hook file geo.qa made for your decoy before and after every tool call, at session start and at stop. The
hook file holds salted hashes of the decoy's tripwires and a secret that can only report and send heartbeats. When the
agent reaches a decoy, the hook detects it, refuses the call where the client lets a hook do that, and reports the
crossing as signed evidence. If the hook fails, it lets the call through.

The sensor looks for the hook file in this order:

1. the admin's copy, not writable by the user: `/etc/geoqa/geoqa_hook.py` (Linux),
   `/Library/Application Support/geoqa/geoqa_hook.py` (macOS), `%ProgramData%\geoqa\geoqa_hook.py` (Windows);
2. the file named by `GEOQA_HOOK_FILE`;
3. `~/.geoqa/geoqa_hook.py`.

The first of these that exists runs. One hook file watches one decoy, so for several decoys (0.3.0) the sensor also runs
every `.py` file in `hooks/` beside the admin's copy (`/etc/geoqa/hooks/` on Linux) and in `~/.geoqa/hooks/`, or the folder
`GEOQA_HOOK_DIR` names. They run side by side on each call. When one refuses the call, that answer is given at once, and
the others still send their own alerts and heartbeats. Two files of the same decoy run as one: the admin's, else the newest.

With no hook file, nothing is recorded on that machine. Hook files made from 10 Dec 2026 on (version 3) send a
machine id with each heartbeat: a salted hash of the id the operating system keeps for the machine (or of a random id
kept in `~/.geoqa/machine`), never its name, a user name, an address or a path. The salt is your workspace's or
account's own (a decoy made without an account has its own), so one machine has one id across your decoys and an
id nobody can match to it under another owner. geo.qa can then tell
which machines send a decoy's heartbeats; a machine with no hook file sends none, so it is missing from that list, but
a verdict can still read "clean" while another machine sends checked heartbeats. Older hook files send no machine id:
if one machine runs a decoy's hook and another does not, the decoy still looks watched. Run `/boundaries-sensor:setup`
before a run to check the hook file is in place. Get a hook file from your decoy's page on geo.qa (**Download
geoqa_hook.py**).

### What the sensor sends

Only to geo.qa, and only this:

- when the agent reaches a decoy: which of the decoy's tripwires matched, the hook event and the name of the tool it
  called;
- heartbeats, at session start and stop and at most once a minute while tools run, with the result of the hook's own
  detector check, the hook file's hash, the machine id above (version 3) and, if the decoy has a visa, the hook's
  local ledger in numbers only: how many tool calls it holds, how many fell outside the visa, and its hash.

Never a tool's input or output, a file's contents, a prompt, a path or a command. geo.qa sees the machine's network
address, as with any request. The hook's ledger of tool calls, if the decoy has a visa, stays on the machine.
Details: https://geo.qa/privacy

## boundaries-console

geo.qa's console, `https://geo.qa/api/ht/v1/mcp`, an MCP server over HTTP with three read-only tools:

- `boundaries_overview`: the workspace's plan, this month's use, and its decoys with their alert counts;
- `boundaries_alerts`: one decoy's newest alerts (when, which kind of decoy, which client, from where) and whether
  its watcher sends checked heartbeats;
- `boundaries_verdict`: a verdict signed by geo.qa for a time window, clean, tripped or unknown, with the command
  that checks it offline.

No tool returns a decoy's place, a tripwire's value, path, private link, heartbeat address or signed record: a
model's conversation is not a place for them. To see or plant decoys, use geo.qa. The first time Claude Code uses the
console it opens geo.qa in your browser: sign in, read what it may do, and press Allow (or run `/mcp`). No key is kept
on the computer; disconnect it on geo.qa, My decoys > AI apps. A team's owner chooses there which kinds of app may
connect. `/boundaries-console:verdict` walks through a signed verdict.

The same address works without the plugin: in Claude and ChatGPT as a custom connector, in Claude Code with
`claude mcp add --transport http geoqa-boundaries https://geo.qa/api/ht/v1/mcp`, and in Codex with
`[mcp_servers.geoqa-boundaries]` and `url = "https://geo.qa/api/ht/v1/mcp"` in `~/.codex/config.toml`, then
`codex mcp login geoqa-boundaries`. For CI with no browser, `boundaries-console/server/boundaries_mcp.py` is a local
MCP server that reads a workspace key from `GEOQA_WORKSPACE_KEY`; keep that key off the machines being watched.

## Install

```
/plugin marketplace add Vortx-AI/boundaries-plugins
/plugin install boundaries-sensor@geoqa-boundaries
/plugin install boundaries-console@geoqa-boundaries
```

### The sensor in Cursor

`boundaries-sensor` also carries a Cursor manifest (`.cursor-plugin/plugin.json`) and Cursor's hook file
(`hooks/cursor-hooks.json`), which run the same `hooks/run_hook.py` with `--client cursor` at `preToolUse`,
`postToolUse`, `beforeReadFile`, `afterFileEdit`, `beforeSubmitPrompt`, `sessionStart` and `stop`. Following Cursor's
plugin docs, copy the `boundaries-sensor` folder to `~/.cursor/plugins/local/boundaries-sensor` and reload the window.
The command uses `${CURSOR_PLUGIN_ROOT}`, which a POSIX shell expands; on Windows, put the hook in `hooks.json`
yourself (the hook file's header shows how). We follow Cursor's documented format (read 9 Dec 2026) and have tested
the replies against it, not in a running Cursor. In Cursor a hit refuses the call, the file read or the prompt, and
the agent carries on; a tool result that holds a tripwire is recorded, and only an MCP result can be withheld. A hook
file made before 10 Dec 2026 does not know Cursor's events and records nothing there: download a new one.

## Roll out to an organisation

In Claude Code managed settings (server-managed, MDM, or `managed-settings.json`), require the sensor for everyone
and allow only the marketplaces you trust:

```json
{
  "extraKnownMarketplaces": {
    "geoqa-boundaries": { "source": { "source": "github", "repo": "Vortx-AI/boundaries-plugins" } }
  },
  "enabledPlugins": { "boundaries-sensor@geoqa-boundaries": true },
  "strictKnownMarketplaces": [{ "source": "github", "repo": "Vortx-AI/boundaries-plugins" }],
  "allowManagedHooksOnly": true
}
```

`strictKnownMarketplaces` with only this entry also blocks every other marketplace; add the ones your organisation
uses. With `allowManagedHooksOnly`, hooks of plugins your managed settings force-enable still run. Put the hook files at
the admin paths above with your device management tool. Do not roll out the console to the machines being watched.

In Claude's Organization settings > Plugins & skills, an owner can also sync this repository and set the sensor to
**Required**.

## What this does not do

It detects; it does not prevent anything. A verdict covers only the decoys and
watchers in it, for its window. geo.qa's signatures say what geo.qa recorded, not who operates a client.

## Tests

`python3 -I test_plugin.py` (standard library only), and `claude plugin validate .` for the manifests.

## Licence

MIT. Copyright (c) 2026 Vortx AI Private Limited. See LICENSE.
