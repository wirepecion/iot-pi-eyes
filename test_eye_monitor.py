"""Run:  python3 test_eye_monitor.py     (needs opencv + numpy; no model file, camera or MQTT broker)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eye_monitor as em

CLOSED = [((0, 0, 9, 9), 0.9, "close_eyes"), ((20, 0, 29, 9), 0.8, "close_eyes")]
OPEN = [((0, 0, 9, 9), 0.9, "open_eyes"), ((20, 0, 29, 9), 0.8, "open_eyes")]


# ---------------- classify: detections -> state, p_closed ----------------
def test_no_detections_is_no_face():
    assert em.classify([]) == ("no_face", 0.0)


def test_open_eyes():
    assert em.classify(OPEN) == ("open", 0.0)


def test_closed_eyes():
    assert em.classify(CLOSED) == ("closed", 1.0)


def test_mixed_uses_confidence_share():
    state, p = em.classify([((0, 0, 9, 9), 0.9, "close_eyes"), ((20, 0, 29, 9), 0.4, "open_eyes")])
    assert state == "closed" and round(p, 2) == 0.69


def test_equal_confidence_is_open():                   # closed only when p_closed > 0.5
    assert em.classify([((0, 0, 9, 9), 0.8, "close_eyes"), ((20, 0, 29, 9), 0.8, "open_eyes")])[0] == "open"


# ---------------- DrowsyTracker ----------------
def run(tracker, seconds, state, t0, fps=10):
    out = None
    for i in range(round(seconds * fps)):
        out = tracker.update(t0 + i / fps, state)
    return out, t0 + seconds


def settled():
    """A tracker that has seen 25 s of open eyes, so PERCLOS stays low and only the closed-timer rule is tested."""
    tr = em.DrowsyTracker()
    run(tr, 25.0, "open", -25.0)
    return tr


def test_closed_just_under_limit_is_not_drowsy():
    tr = settled()
    (perclos, drowsy), _ = run(tr, 1.4, "closed", 0)
    assert drowsy is False


def test_closed_1_5_seconds_is_drowsy():
    tr = settled()
    (perclos, drowsy), _ = run(tr, 1.6, "closed", 0)
    assert drowsy is True


def test_normal_blinks_are_not_drowsy():
    tr = em.DrowsyTracker()
    t = 0
    for _ in range(10):
        (_, d), t = run(tr, 2.0, "open", t)
        (_, d), t = run(tr, 0.3, "closed", t)
        assert d is False


def test_short_detector_dropout_does_not_reset_closed_timer():
    tr = settled()
    _, t = run(tr, 1.0, "closed", 0)
    _, t = run(tr, 0.2, "no_face", t)                  # one or two lost frames
    (_, drowsy), _ = run(tr, 0.6, "closed", t)
    assert drowsy is True


def test_eyes_open_longer_than_gap_resets_closed_timer():
    tr = settled()
    _, t = run(tr, 1.0, "closed", 0)
    _, t = run(tr, 0.8, "open", t)
    (_, drowsy), _ = run(tr, 0.8, "closed", t)
    assert drowsy is False


def test_no_face_for_long_resets_closed_timer():
    tr = settled()
    _, t = run(tr, 1.0, "closed", 0)
    _, t = run(tr, 2.0, "no_face", t)
    (_, drowsy), _ = run(tr, 0.5, "closed", t)
    assert drowsy is False


def test_perclos_over_limit_is_drowsy_even_without_long_closure():
    tr = em.DrowsyTracker()
    t = 0.0
    for _ in range(10):                                # 10 x (2 s open + 1 s closed) = 30 s, 1/3 closed
        _, t = run(tr, 2.0, "open", t, fps=2)
        _, t = run(tr, 1.0, "closed", t, fps=2)
    (perclos, drowsy), _ = run(tr, 0.5, "open", t, fps=2)
    assert perclos >= 0.25 and drowsy is True


def test_perclos_needs_15_samples():
    tr = em.DrowsyTracker()
    (perclos, drowsy), _ = run(tr, 1.4, "closed", 0, fps=10)   # 14 samples, all closed, < 1.5 s
    assert perclos == 0.0 and drowsy is False


def test_perclos_window_forgets_old_samples():
    tr = em.DrowsyTracker()
    _, t = run(tr, 5.0, "closed", 0, fps=5)            # closed long ago
    (perclos, _), _ = run(tr, 40.0, "open", t, fps=5)  # 40 s of open eyes
    assert perclos == 0.0


# ---------------- EyeMonitor ----------------
class FakeModel:
    def __init__(self, dets):
        self.dets = dets

    def detect(self, frame, conf=0.35):
        return self.dets


def make(dets, **kw):
    sent, saved = [], []
    mon = em.EyeMonitor(FakeModel(dets), sent.append, save_image=lambda p, f: saved.append(str(p)),
                        snap_dir=Path("snaps"), **kw)
    return mon, sent, saved


def test_payload_has_exactly_the_fields_the_server_expects():
    mon, sent, _ = make(OPEN)
    mon.step("frame", 0.0)
    assert sent == [{"state": "open", "p_closed": 0.0, "perclos": 0.0, "drowsy": False}]
    json.dumps(sent[0])


def test_publishes_once_per_second_not_per_frame():
    mon, sent, _ = make(OPEN)
    for i in range(35):                                 # 3.5 s at 10 fps
        mon.step("frame", i / 10)
    assert len(sent) == 4                               # t = 0, 1, 2, 3


def test_drowsy_reaches_the_payload():
    mon, sent, _ = make(CLOSED)
    for i in range(40):
        mon.step("frame", i / 10)
    assert sent[0]["drowsy"] is False and sent[-1] == {"state": "closed", "p_closed": 1.0, "perclos": 1.0, "drowsy": True}


def test_no_face_payload():
    mon, sent, _ = make([])
    mon.step("frame", 0.0)
    assert sent[0] == {"state": "no_face", "p_closed": 0.0, "perclos": 0.0, "drowsy": False}


def test_snapshot_on_not_ok_only():
    mon, _, saved = make(OPEN)
    mon.on_status(b'{"status":"OK","issues":[]}')
    mon.step("frame", 0.0)
    assert saved == []
    mon.on_status(b'{"status":"NOT OK","issues":["air"]}')
    mon.step("frame", 0.1)
    assert len(saved) == 1 and saved[0].startswith("snaps/alert_") and saved[0].endswith(".jpg")


def test_snapshot_cooldown_30s():
    mon, _, saved = make(OPEN)
    mon.on_status(b'{"status":"NOT OK"}')
    mon.step("frame", 0.0)
    mon.on_status(b'{"status":"NOT OK"}')
    mon.step("frame", 10.0)
    assert len(saved) == 1
    mon.step("frame", 31.0)
    assert len(saved) == 2


def test_bad_status_message_is_ignored():
    mon, _, saved = make(OPEN)
    for raw in (b"not json", b"[]", b"null", b'{"status":5}', b""):
        mon.on_status(raw)
    mon.step("frame", 0.0)
    assert saved == []


def test_missing_mqtt_password_exits():
    try:
        em.main(argv=[], env={})
    except SystemExit as e:
        assert "MQTT_PASS" in str(e.code)
    else:
        raise AssertionError("expected SystemExit")


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items(), key=lambda kv: getattr(getattr(kv[1], "__code__", None), "co_firstlineno", 0))
             if n.startswith("test_")]
    for f in tests:
        f()
        print("ok  ", f.__name__)
    print(f"{len(tests)} passed")
