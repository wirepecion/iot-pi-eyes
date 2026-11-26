"""Raspberry Pi: while a focus session runs, watch the eyes and report the result to the server.

    export SERVER_URL=https://your-server DEVICE_TOKEN=...      (or put them in .env, see .env.example)
    python3 eyes_uplink.py            # Pi camera
    python3 eyes_uplink.py 0          # USB webcam 0
    python3 eyes_uplink.py clip.mp4   # a video file (testing)

Every second it asks the server  GET /api/poll  whether a session is running (`until` is not null).
Only then is the camera opened. The label is written into the server's own status values:

    FOCUS -> state "OK" level 0     NO_EYES -> "WARNING" 1     SLEEP -> "NOT OK" 2

sent on every change and as a heartbeat every 5 s. When the session ends the camera is closed
and nothing more is sent. Sending runs in a background thread so a slow network never slows the camera.
"""
import json
import os
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path

import eyes_monitor as em

STATE_FOR = {"FOCUS": ("OK", 0), "NO_EYES": ("WARNING", 1), "SLEEP": ("NOT OK", 2)}
HEARTBEAT = 5.0     # s between repeats of an unchanged label
POLL_EVERY = 1.0    # s between session checks


class SessionGate:
    """Is a session running? Server answer wins; if the server can't be reached, keep going
    until the last `until` we were told about has passed (Pi clock), so a Wi-Fi blip doesn't stop it."""

    def __init__(self):
        self.until = None

    def update(self, wall, until, ok):
        if ok:
            self.until = until
            return until is not None
        return self.until is not None and wall < self.until


class Reporter:
    """Decides when a label is worth sending: on change, and as a heartbeat."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.label = self.sent_at = None

    def due(self, now, label):
        if label == self.label and now - self.sent_at < HEARTBEAT:
            return None
        self.label, self.sent_at = label, now
        state, level = STATE_FOR[label]
        return {"state": state, "level": level}


class Server:
    """The two calls the Pi makes. Every failure is an OSError."""

    def __init__(self, url, token, timeout=3.0):
        self.base = url.rstrip("/")
        self.query = urllib.parse.urlencode({"token": token})
        self.timeout = timeout

    def _call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{self.base}{path}?{self.query}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return r.read()

    def poll(self):
        """-> `until` (epoch seconds) while a session runs, else None."""
        raw = self._call("GET", "/api/poll")
        try:
            until = json.loads(raw)["until"]
            return None if until is None else float(until)
        except (ValueError, KeyError, TypeError) as e:
            raise OSError(f"unexpected poll answer: {raw[:80]!r}") from e

    def post(self, payload):
        self._call("POST", "/api/data", payload)


class Sender:
    """Posts in a background thread. If it falls behind, the newest payload replaces the waiting one."""

    def __init__(self, post):
        self.post, self.slot, self.closing = post, None, False
        self.cv = threading.Condition()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def send(self, payload):
        with self.cv:
            self.slot = payload
            self.cv.notify()

    def close(self, wait=True):
        with self.cv:
            self.closing = True
            self.cv.notify()
        if wait:
            self.thread.join()

    def _run(self):
        failing = False
        while True:
            with self.cv:
                while self.slot is None and not self.closing:
                    self.cv.wait()
                if self.slot is None:
                    return
                payload, self.slot = self.slot, None
            try:
                self.post(payload)
                failing = False
            except Exception as e:  # noqa: BLE001 - never let the network kill the sender
                if not failing:
                    print(f"send failed: {e}", flush=True)
                failing = True


class Uplink:
    def __init__(self, server, sender, model, open_camera, wall=None):
        import time

        self.server, self.sender, self.model, self.open_camera = server, sender, model, open_camera
        self.wall = wall or time.time
        self.gate, self.lock, self.is_active, self.last_error = SessionGate(), threading.Lock(), False, None

    @property
    def active(self):
        return self.is_active

    def poll_once(self):
        try:
            until, ok = self.server.poll(), True
            self.last_error = None
        except OSError as e:
            until, ok = None, False
            if str(e) != self.last_error:          # log a repeating problem once, not every second
                print(f"poll failed: {e}", flush=True)
            self.last_error = str(e)
        with self.lock:
            was = self.is_active
            self.is_active = self.gate.update(self.wall(), until, ok)
        if self.is_active != was:
            print("session started" if self.is_active else "session ended", flush=True)

    def run_session(self, stop):
        if not self.active or stop.is_set():
            return
        try:
            camera = self.open_camera()
        except (Exception, SystemExit) as e:       # Camera() exits on an unreadable source
            print(f"cannot open camera: {e}", flush=True)
            return
        timer, reporter = em.SleepTimer(), Reporter()
        try:
            while self.active and not stop.is_set():
                item = camera.read()
                if item is None:
                    break
                frame, t = item
                label = timer.update(t, self.model.detect(frame))
                payload = reporter.due(t, label)
                if payload:
                    self.sender.send(payload)
        finally:
            camera.close()

    def serve(self, stop):
        def poll_loop():
            while not stop.is_set():
                self.poll_once()
                stop.wait(POLL_EVERY)

        threading.Thread(target=poll_loop, daemon=True).start()
        while not stop.is_set():
            if self.active:
                self.run_session(stop)
            stop.wait(0.2)


def load_dotenv(path):
    """Read KEY=VALUE lines into os.environ without overriding what is already set."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def main(argv=None, env=None):
    if env is None:
        load_dotenv(em.ROOT / ".env")
        env = os.environ
    argv = sys.argv[1:] if argv is None else argv
    token = env.get("DEVICE_TOKEN", "")
    if not token:
        raise SystemExit("DEVICE_TOKEN is not set (copy .env.example to .env and fill it in)")
    url, source = env.get("SERVER_URL", "http://localhost:8000"), (argv[0] if argv else "picamera")

    model = em.Yolo(em.MODEL)
    missing = {em.CLOSED_NAME, em.OPEN_NAME} - set(model.names.values())
    if missing:
        raise SystemExit(f"{em.MODEL.name} has classes {sorted(model.names.values())}; "
                         "set CLOSED_NAME / OPEN_NAME in eyes_monitor.py")

    server = Server(url, token)
    sender = Sender(server.post)
    stop = threading.Event()
    print(f"waiting for a focus session on {url}; Ctrl+C to stop", flush=True)
    try:
        Uplink(server, sender, model, lambda: em.Camera(source)).serve(stop)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        sender.close()


if __name__ == "__main__":
    main()
