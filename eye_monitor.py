"""Raspberry Pi: camera -> eyes.onnx -> open / closed / drowsy -> MQTT topic pi/eyes.

    python3 eye_monitor.py                    # Pi camera (what runs in the system)
    python3 eye_monitor.py --image eye.jpg    # test the model on one photo: prints state and p_closed
    python3 eye_monitor.py 0                  # USB webcam 0
    python3 eye_monitor.py clip.mp4           # a video file

Publishes JSON to `pi/eyes` once a second:  {"state": "open|closed|no_face", "p_closed": 0.0-1.0,
"perclos": 0.0-1.0, "drowsy": true|false}.   monitor.py beeps on drowsy, uploader.py sends it to the laptop.
Listens on `pi/status`: when monitor.py says "NOT OK" it saves snapshots/alert_<time>.jpg (at most one per 30 s).

Settings come from the environment or .env (see .env.example). Only this program may use the camera.
"""
import json
import os
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# ---- thresholds (from project-instruction.md section 6) ----
CLOSED_THRESHOLD = 0.5      # p_closed above this = eyes closed
CLOSED_SECONDS = 1.5        # eyes closed this long in a row = drowsy (a normal blink is < 0.5 s)
PERCLOS_LIMIT = 0.25        # share of time eyes were closed in the last 30 s
WINDOW_SECONDS = 30
MIN_SAMPLES = 15            # no PERCLOS verdict before this many frames
PUBLISH_EVERY = 1.0         # s between MQTT messages
SNAP_COOLDOWN = 30          # s between alert photos
# ---- ours: the detector can lose the eyes for a frame or two; shorter gaps don't restart the timer ----
GAP = 0.5
CLOSED_NAME, OPEN_NAME = "close_eyes", "open_eyes"      # class names in the model


def classify(detections):
    """Per-frame detections [(box, conf, class_name)] -> (state, p_closed).
    p_closed is the closed-eye share of the total detection confidence."""
    closed = sum(c for _, c, n in detections if n == CLOSED_NAME)
    opened = sum(c for _, c, n in detections if n == OPEN_NAME)
    if closed + opened == 0:
        return "no_face", 0.0
    p = closed / (closed + opened)
    return ("closed" if p > CLOSED_THRESHOLD else "open"), float(p)


class DrowsyTracker:
    """drowsy = eyes closed >= CLOSED_SECONDS in a row, or PERCLOS >= PERCLOS_LIMIT over the last 30 s."""

    def __init__(self):
        self.history = deque()          # (time, closed?) for frames where eyes were found
        self.closed_since = self.last_closed = None

    def update(self, now, state):
        """-> (perclos, drowsy)"""
        if state != "no_face":
            self.history.append((now, state == "closed"))
        while self.history and now - self.history[0][0] > WINDOW_SECONDS:
            self.history.popleft()

        if state == "closed":
            self.closed_since = self.closed_since if self.closed_since is not None else now
            self.last_closed = now
        elif self.last_closed is not None and now - self.last_closed > GAP:
            self.closed_since = None
        closed_for = now - self.closed_since if self.closed_since is not None else 0.0

        perclos = 0.0
        if len(self.history) >= MIN_SAMPLES:
            perclos = sum(c for _, c in self.history) / len(self.history)
        return perclos, closed_for >= CLOSED_SECONDS or perclos >= PERCLOS_LIMIT


class EyeMonitor:
    """One camera frame in, at most one MQTT message per second out."""

    def __init__(self, model, publish, save_image=None, snap_dir=ROOT / "snapshots"):
        self.model, self.publish = model, publish
        self.save_image = save_image or self._write_jpg
        self.snap_dir = Path(snap_dir)
        self.tracker = DrowsyTracker()
        self.last_pub = self.last_snap = None
        self.snap_requested = False

    @staticmethod
    def _write_jpg(path, frame):
        import cv2

        path.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(path), frame)

    def on_status(self, raw):
        """Message from monitor.py on `pi/status`. NOT OK -> take a photo."""
        try:
            if json.loads(raw).get("status") == "NOT OK":
                self.snap_requested = True
        except (ValueError, AttributeError, TypeError):
            pass

    def step(self, frame, now):
        state, p_closed = classify(self.model.detect(frame))
        perclos, drowsy = self.tracker.update(now, state)

        if self.last_pub is None or now - self.last_pub >= PUBLISH_EVERY:
            self.last_pub = now
            payload = {"state": state, "p_closed": round(p_closed, 2),
                       "perclos": round(perclos, 2), "drowsy": bool(drowsy)}
            self.publish(payload)
            print(payload, flush=True)

        if self.snap_requested and (self.last_snap is None or now - self.last_snap > SNAP_COOLDOWN):
            self.save_image(self.snap_dir / f"alert_{int(time.time())}.jpg", frame)
            self.last_snap, self.snap_requested = now, False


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


def connect_mqtt(host, port, user, password, on_status):
    """Connects in the background and reconnects by itself; messages are dropped while offline."""
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set(user, password)
    client.on_connect = lambda c, u, f, rc, p=None: (print("MQTT connected:", rc, flush=True), c.subscribe("pi/status"))
    client.on_message = lambda c, u, msg: on_status(msg.payload)
    client.reconnect_delay_set(1, 30)
    client.connect_async(host, port)
    client.loop_start()
    return client


def main(argv=None, env=None):
    if env is None:
        load_dotenv(ROOT / ".env")
        env = os.environ
    argv = sys.argv[1:] if argv is None else argv

    from eyes_model import Camera, Yolo

    model_path = Path(env.get("MODEL_PATH") or ROOT / "models" / "eyes.onnx")

    if len(argv) == 2 and argv[0] == "--image":          # no MQTT needed for this test
        import cv2

        img = cv2.imread(argv[1])
        if img is None:
            raise SystemExit(f"cannot read image: {argv[1]}")
        state, p = classify(Yolo(model_path).detect(img))
        print(f"state = {state}   p_closed = {p:.2f}")
        return

    password = env.get("MQTT_PASS", "")
    if not password:
        raise SystemExit("MQTT_PASS is not set (copy .env.example to .env and fill it in)")
    model = Yolo(model_path)
    missing = {CLOSED_NAME, OPEN_NAME} - set(model.names.values())
    if missing:
        raise SystemExit(f"{model_path.name} has classes {sorted(model.names.values())}; "
                         "set CLOSED_NAME / OPEN_NAME in eye_monitor.py")

    holder = {}
    monitor = EyeMonitor(model, lambda p: holder["client"].publish("pi/eyes", json.dumps(p)))
    holder["client"] = connect_mqtt(env.get("MQTT_HOST", "localhost"), int(env.get("MQTT_PORT", "1883")),
                                    env.get("MQTT_USER", "pi"), password, monitor.on_status)
    camera = Camera(argv[0] if argv else "picamera")
    print("watching; Ctrl+C to stop", flush=True)
    try:
        while (item := camera.read()) is not None:
            frame, _ = item
            monitor.step(frame, time.time())
    except KeyboardInterrupt:
        pass
    finally:
        camera.close()
        holder["client"].loop_stop()


if __name__ == "__main__":
    main()
