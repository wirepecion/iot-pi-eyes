# Eyes uplink: send eye state to the server during a focus session (short design)

> **Superseded** by `project-instruction.md`: the project moved to MQTT (`pi/eyes`) with `eye_monitor.py`; this HTTP / focus-session version was removed from the repo (see git history, commit 1714a0f).

## Intent
While a focus session runs, the Pi watches the user's eyes with `models/eyes.onnx` and reports
FOCUS / SLEEP / NO_EYES to the Smart Desk Box server, so the web app can show it. Outside a session
the camera is off (privacy, Pi CPU).

## Goals / non-goals / anti-goals
- Goals: new `pi/eyes_uplink.py`; eye status is written into the server's existing `state`/`level` values (OK / WARNING / NOT OK); follows the existing
  Pi-calls-server pattern (`/api/poll`, `/api/data`).
- Non-goals: web app UI for the eye state (later); changing `/api/poll`; touching the gateway's
  sensor/servo code (not in these repos).
- Anti-goals: camera running outside a session; 
  crashing or freezing when the network drops.

## Approaches
- **A. Standalone script (chosen).** Own process beside the gateway; polls the server itself.
- B. Library the gateway imports. Rejected: depends on gateway team's code, which we can't see.

## Design
- **Session signal:** `GET /api/poll?token=` every 1 s. Monitor while `until` is non-null
  (timer: from start; locked: once the lock is confirmed). No server change to poll.
- **Camera:** opened on session start, closed on end (reuses `Camera`, `Yolo`, `SleepTimer`
  from `eyes_monitor.py`; a fresh `SleepTimer` each session).
- **Send:** `POST /api/data?token=` with the database's own values, written straight into `state`/`level`:
  FOCUS -> `{"state":"OK","level":0}`, NO_EYES -> `{"state":"WARNING","level":1}`,
  SLEEP -> `{"state":"NOT OK","level":2}`. Sent on each label change and as a heartbeat every 5 s.
  When the session ends the script just stops sending (the gateway's next reading restores its own `state`).
- **Fail-safe:** if polling fails, keep monitoring until the last known `until` passes on the
  Pi's own clock, then stop. Send failures are logged and retried on the next tick; the
  inference loop never blocks on the network (sending happens off the camera loop).
- **Config:** env vars `SERVER_URL`, `DEVICE_TOKEN` (same names the gateway uses); camera source
  arg like `eyes_monitor.py`.
- **Server change:** none. `clean()` already accepts `state` and `level`.
- **Tests:** fake poll server + fake camera/model drive the script: starts on `until`, stops on
  null, sends on change, heartbeat, stops sending at end, survives server errors. No hardware needed.
- **Left to the builder:** thread layout, log wording, README section in `captioning/README.md`.

## Known limit (your choice: Pi writes `state` directly)
The gateway also writes `state` from its sensor rules. Whichever POST arrives last wins, so during a
session the pill can flicker between the two. A worst-of merge on the server (eye_state + gateway state)
would fix it later without changing this script's labels.

## My calls (not yet agreed with you)
NO_EYES = WARNING, 5 s heartbeat, env var names, Pi-clock fail-safe.
