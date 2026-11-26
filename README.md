# Eye-state uplink for the Raspberry Pi

Runs on the Pi next to the Smart Desk Box. While a **focus session** is running it watches the camera with a
small YOLO model (`models/eyes.onnx`) and writes the result into the server's `state` / `level`.
Outside a session the camera is off.

| Eye label | meaning | `state` | `level` |
|---|---|---|---|
| `FOCUS` | eyes open, or closed < 3 s (blinks don't count) | `OK` | 0 |
| `NO_EYES` | no eyes found for 5 s | `WARNING` | 1 |
| `SLEEP` | eyes closed 3 s in a row | `NOT OK` | 2 |

## Set up (on the Pi, 64-bit Raspberry Pi OS)

```bash
git clone https://github.com/wirepecion/iot-pi-eyes.git
cd iot-pi-eyes
./setup.sh                 # apt + virtualenv + pip; creates .env     (add --service to start on boot)
nano .env                  # SERVER_URL=...   DEVICE_TOKEN=...  (same token as the server's .env)
.venv/bin/python eyes_uplink.py
```

Camera source: nothing = Pi camera, `0` = USB webcam 0, or a video file (`.venv/bin/python eyes_uplink.py clip.mp4`).

## How it works

1. Every second: `GET /api/poll?token=…`. A session is running when `until` is not null.
2. Session starts → open the camera, run the model, apply the 3 s / 5 s rules.
3. Send `{"state","level"}` to `POST /api/data?token=…` on every label change and as a heartbeat every 5 s
   (in a background thread, so a slow network never slows the camera).
4. Session ends → close the camera, stop sending.

If the server can't be reached, it keeps going until the last known `until` passes (Pi clock), so a Wi-Fi blip
doesn't stop a session. Wrong token or server down: it logs once and keeps retrying.

**Known limit:** the gateway also writes `state` (from the sensors). Whichever POST arrives last wins, so during a
session the status pill can flicker between the two. A "worst of both" rule on the server would fix it.

## Files

| File | Purpose |
|---|---|
| `eyes_uplink.py` | the program: poll, camera, send |
| `eyes_monitor.py` | model + timing rules (`Yolo`, `SleepTimer`, `Camera`); also runs alone: `python3 eyes_monitor.py [source] [out.mp4]` prints labels and saves `snapshots/` |
| `models/eyes.onnx` | the trained model (YOLO26n, classes `close_eyes`, `open_eyes`) |
| `setup.sh`, `.env.example`, `requirements.txt` | install and config |
| `test_uplink.py`, `test_timer.py` | tests, no camera or server needed: `python3 test_uplink.py` |
| `docs/` | design and plan |

## Tests

```bash
.venv/bin/python test_timer.py && .venv/bin/python test_uplink.py
```

**Tested on a PC:** all unit tests; the whole loop against the real server (`IOT-final-project-server`) with the real
model on a video of open → closed → open eyes (server saw `level` 0 → 2 → 0; nothing sent after the session ended).
**Not tested:** the Pi camera, speed on the Pi, `setup.sh` / the systemd service on a real Pi.

## Licences

The model was trained on the Roboflow Universe *sleep* v6 dataset (CC BY 4.0, https://universe.roboflow.com/yolo-i9xsa/sleep-z8rzd/dataset/6)
with Ultralytics YOLO (AGPL-3.0): fine for coursework and private use, check before you distribute it.
Training code: https://github.com/wirepecion/iot-model
