#!/usr/bin/env bash
# One-time setup on the Raspberry Pi:   ./setup.sh            install everything
#                                       ./setup.sh --service  ... and start on boot
set -euo pipefail
cd "$(dirname "$0")"

sudo apt-get install -y python3-venv python3-picamera2 || echo "apt step failed: Pi camera may not work (USB webcams still do)"
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
[ -f models/eyes.onnx ] || { echo "models/eyes.onnx is missing"; exit 1; }

if [ "${1:-}" = "--service" ]; then
  sudo tee /etc/systemd/system/eyes-uplink.service >/dev/null <<UNIT
[Unit]
Description=Eye-state uplink (Smart Desk Box)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart=$PWD/.venv/bin/python $PWD/eyes_uplink.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable --now eyes-uplink
  echo "Service started. Logs: journalctl -u eyes-uplink -f"
fi

echo
echo "Done. Now edit .env (SERVER_URL, DEVICE_TOKEN), then run:  .venv/bin/python eyes_uplink.py"
