#!/usr/bin/env bash
# Installs everything the Ubuntu ground-station laptop needs to receive the video.
# Run as your NORMAL user (it calls sudo where needed):
#
#   bash ground/install_ground.sh                # packages + wfb-ng + RTL8812AU driver (AWUS036ACH)
#   bash ground/install_ground.sh --no-driver    # skip the driver (e.g. ground card is an AWUS036ACM)
#
# The script is safe to re-run. Reboot after the first run so the driver loads cleanly.
set -euo pipefail

WFB_DIR="${WFB_DIR:-$HOME/wfb-ng}"
DRIVER_DIR="${DRIVER_DIR:-$HOME/8812au-20210820}"
SKIP_DRIVER=0

usage() {
  sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    --no-driver) SKIP_DRIVER=1 ;;
    -h|--help)   usage; exit 0 ;;
    *) echo "Unknown option: $arg"; usage; exit 1 ;;
  esac
done

if [ "$(id -u)" -eq 0 ]; then
  echo "Please run this as your normal user, not root. It uses sudo itself."
  exit 1
fi

echo "==> Installing packages"
sudo apt-get update
sudo apt-get install -y \
  git build-essential libpcap-dev libsodium-dev libevent-dev \
  iw rfkill python3 bc dkms libelf-dev \
  gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
  gstreamer1.0-plugins-bad gstreamer1.0-libav
sudo apt-get install -y "linux-headers-$(uname -r)" || \
  echo "WARNING: could not install headers for $(uname -r); the driver build may fail."

echo "==> Building wfb-ng in $WFB_DIR"
if [ ! -d "$WFB_DIR/.git" ]; then
  git clone https://github.com/svpcom/wfb-ng.git "$WFB_DIR"
fi
( cd "$WFB_DIR" && make all_bin )

if [ "$SKIP_DRIVER" -eq 0 ]; then
  echo "==> Installing the RTL8812AU driver (AWUS036ACH)"
  if [ ! -d "$DRIVER_DIR/.git" ]; then
    git clone https://github.com/morrownr/8812au-20210820.git "$DRIVER_DIR"
  fi
  ( cd "$DRIVER_DIR" && sudo ./install-driver.sh NoPrompt )
  # Newer kernels ship an in-kernel driver that claims the card but does not inject.
  echo "blacklist rtw88_8812au" | sudo tee /etc/modprobe.d/blacklist-rtw88-8812au.conf >/dev/null
fi

echo
echo "Done."
if [ ! -f "$WFB_DIR/gs.key" ]; then
  echo "Next: copy the ground key from the drone Pi:"
  echo "  scp pi@<pi-ip>:~/wfb-ng/gs.key $WFB_DIR/gs.key"
fi
echo "Then reboot, plug in the Alfa card, and run:  python3 ground/wfb_gs_rx.py"
