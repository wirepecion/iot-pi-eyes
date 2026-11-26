#!/usr/bin/env bash
# One-time setup on the Raspberry Pi:   ./setup.sh             install everything
#                                       ./setup.sh --service   ... and start eye_monitor.py on boot
# The virtualenv is ~/sensor-env (shared with monitor.py and uploader.py); change it with VENV=/path ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"
VENV="${VENV:-$HOME/sensor-env}"

sudo apt-get install -y python3-venv python3-opencv python3-picamera2
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install -r requirements.txt
[ -f .env ] || cp .env.example .env
[ -f models/eyes.onnx ] || { echo "models/eyes.onnx is missing"; exit 1; }

if [ "${1:-}" = "--service" ]; then
  sudo tee /etc/systemd/system/eye-monitor.service >/dev/null <<UNIT
[Unit]
Description=Eye monitor (camera + eyes.onnx -> MQTT pi/eyes)
After=network-online.target mosquitto.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart=$VENV/bin/python $PWD/eye_monitor.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable --now eye-monitor
  echo "Service started. Logs: journalctl -u eye-monitor -f"
fi

echo
echo "Done. Put the MQTT password in .env (MQTT_PASS), then test the model on one photo:"
echo "  $VENV/bin/python eye_monitor.py --image some_eye.jpg"
echo "and run it:  $VENV/bin/python eye_monitor.py"
