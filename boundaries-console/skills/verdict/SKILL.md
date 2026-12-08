---
name: verdict
description: Say whether the workspace's decoys were crossed in a time window, with a verdict signed by geo.qa that anyone can check offline. Use when the person asks whether an agent run, a day or a week stayed inside its boundaries, or wants evidence of it.
---

# A signed boundary verdict

1. Ask for the window if the person did not give one (start, and end if not now), as UTC times.
2. Call `boundaries_verdict` with `since` and `until`, and `set_id` only if they named one decoy
   (`boundaries_overview` lists them).
3. Report the scope in one line, as the tool states it:
   - **clean**: no decoy was crossed, and the watchers were seen armed for the whole window;
   - **tripped**: at least one alert in the window (or a counter reset or overflow); call `boundaries_alerts` for the
     decoy and say when, which kind of decoy, which client and from where;
   - **unknown**: no alert, but the watchers were not seen armed throughout, so it is not a clean result.
4. Offer the signed text (`signed`) as a file, and the one command that checks it offline.

Say "detects", never "prevents". A clean verdict covers only the decoys and watchers in it, for that window; it is not
a statement about anything they do not watch. Never ask for or repeat a decoy's place, key or link: the tools do not
return them on purpose.
