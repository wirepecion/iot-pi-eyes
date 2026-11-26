# Eyes Uplink Implementation Plan

> **Superseded** by `project-instruction.md`: the project moved to MQTT (`pi/eyes`) with `eye_monitor.py`; this HTTP / focus-session version was removed from the repo (see git history, commit 1714a0f).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Pi script that, only while a focus session runs, watches the camera with `eyes.onnx` and writes the result into the server's `state`/`level`.

**Architecture:** New `pi/eyes_uplink.py` reuses `Yolo`, `SleepTimer`, `Camera` from `pi/eyes_monitor.py`. A background poller reads `/api/poll`; the main loop opens the camera only while a session is active; a background sender posts to `/api/data` so inference never waits on the network.

**Tech Stack:** Python 3 standard library (`urllib`, `threading`, `queue`) plus what `pi/requirements.txt` already has. Tests are plain functions in the style of `pi/test_timer.py`; no hardware, no model file.

**Spec:** `docs/superpowers/specs/2026-11-26-eyes-uplink-design.md`

## Global Constraints

- Poll: `GET {SERVER_URL}/api/poll?token={DEVICE_TOKEN}` every 1 s. Monitoring is on while `until` is non-null.
- Send: `POST {SERVER_URL}/api/data?token=...`, JSON body only `{"state":..., "level":...}`:
  FOCUS → `OK`/0, NO_EYES → `WARNING`/1, SLEEP → `NOT OK`/2.
- Send on every label change and as a heartbeat every 5 s. At session end stop sending (no "OFF").
- Fail-safe: if polling fails, keep monitoring until the last known `until` passes on the Pi clock (`time.time()`), then stop.
- Camera is open only during a session; a fresh `SleepTimer` each session.
- Env vars `SERVER_URL`, `DEVICE_TOKEN`; optional camera source argv like `eyes_monitor.py` (default `picamera`).
- No server change, no change to `eyes_monitor.py` behaviour. No git commits unless the user asks.

## Review Focus

- Wrong token (`401`) on poll or send: log it, stay idle/keep running, never crash.
- Poll body without `until`, or not JSON: treated as a failed poll.
- `SERVER_URL` with a trailing slash, or `DEVICE_TOKEN` unset: slash tolerated; unset token exits at start with a clear message.
- Camera fails to open when a session starts: log, retry on the next loop, never crash.
- Session ends mid-run: camera is closed and the loop returns to idle.

## File Structure

- Create `pi/eyes_uplink.py`: all logic + `main()`.
- Create `pi/test_uplink.py`: tests for it.
- Modify `README.md` (captioning): short "Send to the server" section.

---

### Task 1: Pure logic — label mapping, session gate, send schedule

**Files:**
- Create: `pi/eyes_uplink.py`
- Test: `pi/test_uplink.py` (add a `__main__` runner like `test_timer.py`)

**Interfaces:**
- Produces:
  - `STATE_FOR: dict[str, tuple[str, int]]` — the mapping in Global Constraints.
  - `HEARTBEAT = 5.0`, `POLL_EVERY = 1.0`.
  - `class SessionGate`: `update(wall: float, until: float | None, ok: bool) -> bool` returns whether monitoring is on. `ok=True`: on iff `until is not None`, remembers `until`. `ok=False`: on iff a remembered `until` exists and `wall < until`.
  - `class Reporter`: `due(now: float, label: str) -> dict | None` returns the payload `{"state","level"}` when `label` differs from the last one sent or `now - last_sent >= HEARTBEAT`, else `None`; `reset()` forgets the last label (call at session start).

- [ ] **Step 1: Write failing tests** `test_mapping`, `test_gate_on_when_until_set_off_when_null`, `test_gate_failsafe_runs_until_last_until_then_stops`, `test_gate_failed_poll_before_any_until_is_off`, `test_reporter_sends_first_then_only_on_change`, `test_reporter_heartbeat_after_5s`, `test_reporter_reset_resends`. Key assertions: `STATE_FOR["SLEEP"] == ("NOT OK", 2)`; gate with `update(100, 150.0, True)` then `update(120, None, False)` is `True` and `update(151, None, False)` is `False`; reporter `due(0,"FOCUS") == {"state":"OK","level":0}`, `due(1,"FOCUS") is None`, `due(5,"FOCUS")` is a payload, `due(6,"SLEEP") == {"state":"NOT OK","level":2}`.
- [ ] **Step 2:** Run `python3 pi/test_uplink.py` — expect failure (module/names missing).
- [ ] **Step 3:** Implement the three items above in `pi/eyes_uplink.py`.
- [ ] **Step 4:** Run `python3 pi/test_uplink.py` — all pass.

### Task 2: Server client and non-blocking sender

**Files:**
- Modify: `pi/eyes_uplink.py`
- Test: `pi/test_uplink.py`

**Interfaces:**
- Produces:
  - `class Server(url: str, token: str, timeout: float = 3.0)`:
    `poll() -> float | None` returns `until`; raises `OSError` on network error, HTTP error (incl. 401), non-JSON, or a body missing the `"until"` key. `post(payload: dict) -> None` raises `OSError` on any failure. Strips a trailing `/` from `url`.
  - `class Sender(post)`: `send(payload)` never blocks — it hands the payload to a daemon thread through a `queue.Queue(maxsize=1)`; if the queue is full the old payload is replaced by the newest. Exceptions from `post` are caught and logged (`print`), never raised. `close()` stops the thread after sending what is queued.

- [ ] **Step 1: Write failing tests** against a real `http.server` fake on `127.0.0.1` port 0 in a thread, recording requests and returning a configurable status/body: `test_poll_returns_until`, `test_poll_null_until_returns_none`, `test_poll_401_raises_oserror`, `test_poll_missing_until_raises_oserror`, `test_poll_connection_refused_raises_oserror`, `test_post_sends_json_with_token_query`, `test_trailing_slash_url`, `test_sender_survives_failing_post`, `test_sender_does_not_block_on_slow_post` (post sleeps 1 s; `send` returns in < 0.1 s).
- [ ] **Step 2:** Run — expect failures.
- [ ] **Step 3:** Implement `Server` with `urllib.request`, wrapping `urllib.error.URLError`/`ValueError`/`KeyError` into `OSError`; implement `Sender`.
- [ ] **Step 4:** Run — all pass.

### Task 3: Orchestration and CLI

**Files:**
- Modify: `pi/eyes_uplink.py`
- Test: `pi/test_uplink.py`

**Interfaces:**
- Consumes: Task 1 and 2 classes; from `eyes_monitor`: `Yolo(path)`, `SleepTimer().update(t, detections) -> label`, `Camera(source)` with `.read() -> (frame, t) | None` and `.close()`, `MODEL`.
- Produces:
  - `class Uplink(server, sender, model, open_camera, wall=time.time, mono=time.monotonic)`:
    `poll_once() -> None` calls `server.poll()`, feeds `SessionGate.update(wall(), until, ok)`; a failure is logged and counted as `ok=False`. `active -> bool`. `run_session(stop: threading.Event) -> None` returns when the gate turns off or `stop` is set: creates a fresh `SleepTimer` and `Reporter`, opens the camera via `open_camera()` (on exception: log and return), loops `read()` → `model.detect(frame)` → `timer.update` → `reporter.due(mono(), label)` → `sender.send(payload)`; always closes the camera in `finally`. `serve(stop) -> None`: starts a daemon thread calling `poll_once()` every `POLL_EVERY`; the main loop calls `run_session` while `active`, otherwise waits 0.2 s on `stop`.
  - `main()`: reads env `SERVER_URL` (default `http://localhost:8000`) and `DEVICE_TOKEN` (exit with a clear message if empty), argv[1] = camera source (default `picamera`); loads `Yolo(MODEL)`; Ctrl+C stops cleanly.

- [ ] **Step 1: Write failing tests** with fakes (`FakeServer` whose `poll` returns scripted values or raises `OSError`; `FakeCamera` yielding scripted frames and recording `closed`; `FakeModel.detect` returning scripted detections per frame; a recording sender): `test_no_camera_opened_while_idle` (`until=None` → `open_camera` never called), `test_session_opens_camera_and_sends_ok`, `test_sleep_after_closed_frames_sends_not_ok` (closed-eye detections for > 3 s of frame time → a `{"state":"NOT OK","level":2}` payload), `test_camera_closed_when_session_ends`, `test_camera_open_failure_does_not_crash`, `test_poll_failure_keeps_running_until_last_until`, `test_second_session_starts_with_fresh_timer` (SLEEP in session 1 does not carry over), `test_missing_token_exits`.
- [ ] **Step 2:** Run — expect failures.
- [ ] **Step 3:** Implement `Uplink` and `main()`; `if __name__ == "__main__": main()`.
- [ ] **Step 4:** Run `python3 pi/test_uplink.py` and `python3 pi/test_timer.py` — all pass.

### Task 4: Docs and end-to-end check against the real server

**Files:**
- Modify: `README.md` (captioning), section "On the Raspberry Pi"

- [ ] **Step 1:** Add a "Send to the server" subsection: env vars, `python3 pi/eyes_uplink.py [source]`, the label → `state`/`level` table, the camera-only-during-session rule, and the known limit that the gateway also writes `state` (last POST wins).
- [ ] **Step 2:** Start the server in-memory from `../IOT-final-project-server` (`cd api && DEVICE_TOKEN=test SQLITE_PATH=/tmp/dev.db uvicorn app.main:app --port 8000`; use the scratchpad for the db path), start a timer session with `curl -X POST localhost:8000/api/session/start -H 'content-type: application/json' -d '{"mode":"timer","minutes":2}'`.
- [ ] **Step 3:** Run `SERVER_URL=http://localhost:8000 DEVICE_TOKEN=test python3 pi/eyes_uplink.py <test video>` (use a clip if one exists; otherwise skip and say so). Expect `curl localhost:8000/api/latest` to show `state` = `OK` (or the label's value). After `POST /api/session/stop` the script closes the camera.
- [ ] **Step 4:** Report what was and was not verified (model path, real camera, Pi speed untested here).
