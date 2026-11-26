# Eye monitor for the Raspberry Pi (`eye_monitor.py`)

Part of the desk-environment system in `project-instruction.md` (section 6). It uses the Pi camera and a small YOLO
model (`models/eyes.onnx`) to see whether the eyes are open or closed, and publishes the result to MQTT
topic `pi/eyes` once a second. `monitor.py` beeps on `drowsy`; `uploader.py` forwards it to the laptop database
(`eyes` table).

```
camera ─► eye_monitor.py ──MQTT pi/eyes──► monitor.py (buzzer) / uploader.py ──► laptop server.py
                ▲
                └──── MQTT pi/status (NOT OK) → saves snapshots/alert_<time>.jpg
```

## Message on `pi/eyes`

```json
{"state": "open", "p_closed": 0.0, "perclos": 0.0, "drowsy": false}
```

| Field | Meaning |
|---|---|
| `state` | `open`, `closed`, or `no_face` (no eyes found) |
| `p_closed` | share of the detection confidence that is "closed eyes" (0 to 1) |
| `perclos` | share of frames with closed eyes in the last 30 s (0 until 15 frames are seen) |
| `drowsy` | `true` when eyes were closed ≥ 1.5 s in a row, **or** `perclos` ≥ 0.25 |

## Set up (on the Pi 5, 64-bit Raspberry Pi OS; Mosquitto already running as in the guide)

```bash
git clone https://github.com/wirepecion/iot-pi-eyes.git
cd iot-pi-eyes
./setup.sh                 # apt + virtualenv ~/sensor-env + pip; creates .env     (add --service to start on boot)
nano .env                  # MQTT_PASS = the password of the MQTT user "pi"
~/sensor-env/bin/python eye_monitor.py --image some_eye.jpg    # quick model check (guide, step 4)
~/sensor-env/bin/python eye_monitor.py                         # run it
```

Only this program may use the camera: don't run a second copy. If `numpy` errors appear: `pip install "numpy<2"` (already pinned).
Other sources for testing: `eye_monitor.py 0` (USB webcam) or `eye_monitor.py clip.mp4`.

## Differences from the guide's `eye_monitor.py`

- **The model is a detector** (finds each eye and says open/closed), not a classifier, so there is no face-crop step,
  no `TRAIN_RGB` / `SCALE` / `MEAN` settings, and no `debug_eye*.jpg`. Class names are read from the model.
- A lost detection for under 0.5 s doesn't restart the 1.5 s closed timer (`GAP`).
- Alert photos go to `snapshots/` instead of the working folder.
- Passwords and the model path come from `.env` instead of being edited into the code.
- The camera format is `RGB888`, which gives OpenCV-ordered (BGR) arrays on Picamera2.
- If the broker is down, it keeps running and reconnects by itself.

## Files

| File | Purpose |
|---|---|
| `eye_monitor.py` | the program: camera, drowsiness rules, MQTT |
| `eyes_model.py` | ONNX reader (`Yolo`) and camera source (`Camera`) |
| `models/eyes.onnx` | trained model (YOLO26n, classes `close_eyes`, `open_eyes`) |
| `setup.sh`, `.env.example`, `requirements.txt` | install and config |
| `test_eye_monitor.py` | tests, no camera or broker needed |
| `requirements-dev.txt` | for running the tests on a PC |
| `docs/` | earlier design (HTTP version, superseded) |

## Tests

```bash
pip install -r requirements-dev.txt     # on a PC; on the Pi the apt packages are enough
python3 test_eye_monitor.py
```

**Tested on a PC:** all rules (22 tests, fake model and fake MQTT publish); the real model on dataset photos
(open → `open`, closed → `closed`) and on a video of open → closed → open eyes (messages `open`, `closed`,
`drowsy: true`, `open`); starting without a broker doesn't crash.
**Not tested:** a real Mosquitto broker with `monitor.py` / `uploader.py`, the Pi camera, speed on the Pi,
`setup.sh` and the service on a real Pi.

## Licences

The model was trained on the Roboflow Universe *sleep* v6 dataset (CC BY 4.0, https://universe.roboflow.com/yolo-i9xsa/sleep-z8rzd/dataset/6)
with Ultralytics YOLO (AGPL-3.0): fine for coursework and private use, check before you distribute it.
Training code: https://github.com/wirepecion/iot-model
