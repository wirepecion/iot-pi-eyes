"""Run:  python3 test_uplink.py     (needs opencv + numpy; no model file, no camera, no real server)"""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eyes_uplink as up

CLOSED = [((0, 0, 9, 9), 0.9, "close_eyes")]
OPEN = [((0, 0, 9, 9), 0.9, "open_eyes")]


# ---------------- Task 1: pure logic ----------------
def test_mapping():
    assert up.STATE_FOR["FOCUS"] == ("OK", 0)
    assert up.STATE_FOR["NO_EYES"] == ("WARNING", 1)
    assert up.STATE_FOR["SLEEP"] == ("NOT OK", 2)


def test_gate_on_when_until_set_off_when_null():
    g = up.SessionGate()
    assert g.update(100, 150.0, True) is True
    assert g.update(101, None, True) is False


def test_gate_failsafe_runs_until_last_until_then_stops():
    g = up.SessionGate()
    g.update(100, 150.0, True)
    assert g.update(120, None, False) is True
    assert g.update(151, None, False) is False


def test_gate_failed_poll_before_any_until_is_off():
    assert up.SessionGate().update(100, None, False) is False


def test_gate_failsafe_forgets_until_after_clean_end():
    g = up.SessionGate()
    g.update(100, 150.0, True)
    g.update(110, None, True)                      # server says: session over
    assert g.update(120, None, False) is False     # a later failed poll must not revive it


def test_reporter_sends_first_then_only_on_change():
    r = up.Reporter()
    assert r.due(0, "FOCUS") == {"state": "OK", "level": 0}
    assert r.due(1, "FOCUS") is None
    assert r.due(2, "SLEEP") == {"state": "NOT OK", "level": 2}


def test_reporter_heartbeat_after_5s():
    r = up.Reporter()
    r.due(0, "FOCUS")
    assert r.due(4.9, "FOCUS") is None
    assert r.due(5.0, "FOCUS") == {"state": "OK", "level": 0}
    assert r.due(9.9, "FOCUS") is None


def test_reporter_reset_resends():
    r = up.Reporter()
    r.due(0, "FOCUS")
    r.reset()
    assert r.due(1, "FOCUS") is not None


# ---------------- Task 2: server client + sender ----------------
class Fake:
    """A tiny HTTP server that records requests and answers what we tell it to."""

    def __init__(self, status=200, body=b'{"service":"ok","locked":false,"until":null}'):
        self.status, self.body, self.requests = status, body, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                outer.requests.append((self.command, self.path, self.rfile.read(n)))
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(outer.body)

            do_GET = do_POST = _do

            def log_message(self, *a):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


def raises_oserror(fn):
    try:
        fn()
    except OSError:
        return True
    return False


def test_poll_returns_until():
    f = Fake(body=b'{"service":"ok","locked":true,"until":1764150600.0}')
    try:
        assert up.Server(f.url, "tok").poll() == 1764150600.0
        assert f.requests[0][1] == "/api/poll?token=tok"
    finally:
        f.close()


def test_poll_null_until_returns_none():
    f = Fake()
    try:
        assert up.Server(f.url, "tok").poll() is None
    finally:
        f.close()


def test_poll_401_raises_oserror():
    f = Fake(status=401, body=b'{"detail":"bad token"}')
    try:
        assert raises_oserror(up.Server(f.url, "bad").poll)
    finally:
        f.close()


def test_poll_missing_until_raises_oserror():
    f = Fake(body=b'{"service":"ok"}')
    try:
        assert raises_oserror(up.Server(f.url, "tok").poll)
    finally:
        f.close()


def test_poll_not_json_raises_oserror():
    f = Fake(body=b"<html>oops</html>")
    try:
        assert raises_oserror(up.Server(f.url, "tok").poll)
    finally:
        f.close()


def test_poll_connection_refused_raises_oserror():
    assert raises_oserror(up.Server("http://127.0.0.1:9", "tok", timeout=1).poll)


def test_post_sends_json_with_token_query():
    f = Fake(body=b'{"ok":true}')
    try:
        up.Server(f.url, "tok").post({"state": "OK", "level": 0})
        method, path, body = f.requests[0]
        assert (method, path) == ("POST", "/api/data?token=tok")
        assert json.loads(body) == {"state": "OK", "level": 0}
    finally:
        f.close()


def test_trailing_slash_url():
    f = Fake()
    try:
        up.Server(f.url + "/", "tok").poll()
        assert f.requests[0][1] == "/api/poll?token=tok"
    finally:
        f.close()


def test_post_401_raises_oserror():
    f = Fake(status=401)
    try:
        assert raises_oserror(lambda: up.Server(f.url, "bad").post({"state": "OK", "level": 0}))
    finally:
        f.close()


def test_sender_survives_failing_post():
    got = []

    def post(p):
        got.append(p)
        if len(got) == 1:
            raise OSError("boom")

    s = up.Sender(post)
    s.send({"n": 1})
    s.close()
    s2 = up.Sender(post)
    s2.send({"n": 2})
    s2.close()
    assert got == [{"n": 1}, {"n": 2}]


def test_sender_does_not_block_on_slow_post():
    s = up.Sender(lambda p: time.sleep(1))
    t0 = time.monotonic()
    s.send({"a": 1})
    s.send({"a": 2})
    s.send({"a": 3})
    assert time.monotonic() - t0 < 0.2
    s.close(wait=False)


def test_sender_keeps_newest_when_backed_up():
    got, gate = [], threading.Event()

    def post(p):
        gate.wait(2)
        got.append(p)

    s = up.Sender(post)
    s.send({"n": 1})
    time.sleep(0.1)            # worker is now stuck inside post(1)
    s.send({"n": 2})
    s.send({"n": 3})           # replaces 2
    gate.set()
    s.close()
    assert got == [{"n": 1}, {"n": 3}]


# ---------------- Task 3: orchestration ----------------
class FakeServer:
    def __init__(self, until=None):
        self.until, self.fail = until, False

    def poll(self):
        if self.fail:
            raise OSError("down")
        return self.until


class RecSender:
    def __init__(self):
        self.sent = []

    def send(self, p):
        self.sent.append(p)


class FakeModel:
    def __init__(self, per_frame):
        self.per_frame = per_frame

    def detect(self, frame, conf=0.35):
        return self.per_frame(frame)


class FakeCamera:
    """Frames are ints 0..n-1 at dt seconds apart. on_frame(i) lets a test change the world mid-session."""

    def __init__(self, n, dt=0.1, on_frame=None):
        self.n, self.dt, self.i, self.closed, self.on_frame = n, dt, 0, False, on_frame

    def read(self):
        if self.i >= self.n:
            return None
        i, self.i = self.i, self.i + 1
        if self.on_frame:
            self.on_frame(i)
        return i, i * self.dt

    def close(self):
        self.closed = True


def make(server, model, camera_factory, wall=lambda: 1000.0):
    sender = RecSender()
    return up.Uplink(server, sender, model, camera_factory, wall=wall), sender


def test_no_camera_opened_while_idle():
    opened = []
    u, _ = make(FakeServer(None), FakeModel(lambda f: OPEN), lambda: opened.append(1))
    u.poll_once()
    assert not u.active
    u.run_session(threading.Event())
    assert opened == []


def test_session_opens_camera_and_sends_ok():
    server = FakeServer(until=2000.0)
    cam = FakeCamera(20)
    u, sender = make(server, FakeModel(lambda f: OPEN), lambda: cam)
    u.poll_once()
    u.run_session(threading.Event())
    assert sender.sent[0] == {"state": "OK", "level": 0}
    assert cam.closed


def test_sleep_after_closed_frames_sends_not_ok():
    server = FakeServer(until=2000.0)
    cam = FakeCamera(45)                                  # 4.5 s of frames
    u, sender = make(server, FakeModel(lambda f: CLOSED), lambda: cam)
    u.poll_once()
    u.run_session(threading.Event())
    assert {"state": "NOT OK", "level": 2} in sender.sent


def test_camera_closed_when_session_ends():
    server = FakeServer(until=2000.0)

    def on_frame(i):
        if i == 5:
            server.until = None
            u.poll_once()

    cam = FakeCamera(1000, on_frame=on_frame)
    u, sender = make(server, FakeModel(lambda f: OPEN), lambda: cam)
    u.poll_once()
    u.run_session(threading.Event())
    assert cam.closed and cam.i < 20                      # stopped soon after the session ended


def test_camera_open_failure_does_not_crash():
    def boom():
        raise OSError("no camera")

    u, sender = make(FakeServer(until=2000.0), FakeModel(lambda f: OPEN), boom)
    u.poll_once()
    u.run_session(threading.Event())                       # returns, no exception
    assert sender.sent == []


def test_camera_systemexit_does_not_crash():
    def boom():
        raise SystemExit("cannot open video source: x")   # what eyes_monitor.Camera does

    u, sender = make(FakeServer(until=2000.0), FakeModel(lambda f: OPEN), boom)
    u.poll_once()
    u.run_session(threading.Event())
    assert sender.sent == []


def test_poll_failure_keeps_running_until_last_until():
    server = FakeServer(until=1050.0)
    now = [1000.0]
    cam = FakeCamera(10000)

    def on_frame(i):
        if i == 3:
            server.fail = True
        if i >= 3:
            now[0] += 10                                   # 10 s of Pi time per frame
            u.poll_once()

    cam.on_frame = on_frame
    u, sender = make(server, FakeModel(lambda f: OPEN), lambda: cam, wall=lambda: now[0])
    u.poll_once()
    u.run_session(threading.Event())
    assert cam.closed and 3 < cam.i < 12                   # ran on after the failure, stopped past `until`


def test_second_session_starts_with_fresh_timer():
    server = FakeServer(until=2000.0)
    cams = []

    def factory():
        cams.append(FakeCamera(45))
        return cams[-1]

    u, sender = make(server, FakeModel(lambda f: CLOSED if len(cams) == 1 else OPEN), factory)
    u.poll_once()
    u.run_session(threading.Event())                       # session 1: ends in SLEEP
    sender.sent.clear()
    u.run_session(threading.Event())                       # session 2: open eyes
    assert sender.sent == [{"state": "OK", "level": 0}]


def test_missing_token_exits():
    try:
        up.main(argv=[], env={"SERVER_URL": "http://x"})
    except SystemExit as e:
        assert "DEVICE_TOKEN" in str(e.code)
    else:
        raise AssertionError("expected SystemExit")


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items(), key=lambda kv: kv[1].__code__.co_firstlineno
                                  if callable(kv[1]) and hasattr(kv[1], "__code__") else 0) if n.startswith("test_")]
    for f in tests:
        f()
        print("ok  ", f.__name__)
    print(f"{len(tests)} passed")
