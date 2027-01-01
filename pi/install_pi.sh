#!/usr/bin/env bash
# Installs everything the drone Raspberry Pi needs for the wifibroadcast video link.
# Run as your NORMAL user (it calls sudo where needed):
#
#   bash pi/install_pi.sh                    # packages + wfb-ng + keys
#   bash pi/install_pi.sh --setup-camera     # also enable the Arducam AR0234 (reboot needed)
#   bash pi/install_pi.sh --service          # also start the video link at boot
#
# Options can be combined. The script is safe to re-run.
set -euo pipefail

WFB_DIR="${WFB_DIR:-$HOME/wfb-ng}"
BOOT_CONFIG="${BOOT_CONFIG:-/boot/firmware/config.txt}"
TUNING_DIR="${TUNING_DIR:-/usr/share/libcamera/ipa/rpi/vc4}"
SETUP_CAMERA=0
SETUP_SERVICE=0
NEED_REBOOT=0

usage() {
  sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    --setup-camera) SETUP_CAMERA=1 ;;
    --service)      SETUP_SERVICE=1 ;;
    -h|--help)      usage; exit 0 ;;
    *) echo "Unknown option: $arg"; usage; exit 1 ;;
  esac
done

if [ "$(id -u)" -eq 0 ]; then
  echo "Please run this as your normal user, not root. It uses sudo itself."
  exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Installing packages"
sudo apt-get update
sudo apt-get install -y \
  git build-essential libpcap-dev libsodium-dev libevent-dev \
  iw rfkill python3 \
  gstreamer1.0-tools gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad

echo "==> Building wfb-ng in $WFB_DIR"
if [ ! -d "$WFB_DIR/.git" ]; then
  git clone https://github.com/svpcom/wfb-ng.git "$WFB_DIR"
fi
( cd "$WFB_DIR" && make all_bin )

if [ ! -f "$WFB_DIR/drone.key" ] || [ ! -f "$WFB_DIR/gs.key" ]; then
  echo "==> Generating a new key pair"
  ( cd "$WFB_DIR" && ./wfb_keygen )
else
  echo "==> Keys already exist, keeping them"
fi

if [ "$SETUP_CAMERA" -eq 1 ]; then
  echo "==> Enabling the Arducam AR0234 camera"
  sudo sed -i 's/^camera_auto_detect=1/camera_auto_detect=0/' "$BOOT_CONFIG"
  if ! grep -q '^camera_auto_detect=0' "$BOOT_CONFIG"; then
    echo 'camera_auto_detect=0' | sudo tee -a "$BOOT_CONFIG" >/dev/null
  fi
  if ! grep -q '^dtoverlay=arducam-pivariety' "$BOOT_CONFIG"; then
    echo 'dtoverlay=arducam-pivariety' | sudo tee -a "$BOOT_CONFIG" >/dev/null
  fi
  if [ ! -f "$TUNING_DIR/arducam-pivariety.json" ]; then
    sudo cp "$TUNING_DIR/uncalibrated.json" "$TUNING_DIR/arducam-pivariety.json"
  fi
  NEED_REBOOT=1
fi

if [ "$SETUP_SERVICE" -eq 1 ]; then
  echo "==> Installing the systemd service (starts at boot)"
  sudo tee /etc/systemd/system/wfb-pi-tx.service >/dev/null <<EOF
[Unit]
Description=Wifibroadcast drone video transmitter
After=multi-user.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 $REPO_DIR/pi/wfb_pi_tx.py --wfb-dir $WFB_DIR
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable wfb-pi-tx.service
  echo "    Start it now with:  sudo systemctl start wfb-pi-tx"
  echo "    Watch its log with: journalctl -u wfb-pi-tx -f"
fi

echo
echo "Done."
echo "Next: copy the ground-station key to your laptop:"
echo "  scp $WFB_DIR/gs.key <laptop-user>@<laptop-ip>:~/wfb-ng/gs.key"
echo "(Never commit the .key files to GitHub.)"
if [ "$NEED_REBOOT" -eq 1 ]; then
  echo
  echo "Reboot now to activate the camera:  sudo reboot"
  echo "Then check it with:                 rpicam-hello --list-cameras"
fi
