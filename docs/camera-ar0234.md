# Arducam AR0234 global shutter camera on a Raspberry Pi 4

This is the setup used in this project: the Arducam 2.3 MP AR0234 global shutter camera
(Pivariety, CSI) on Raspberry Pi OS Trixie (kernel 6.18). The stock Pi OS does not detect
it automatically, so you need an overlay and a tuning file.

`bash pi/install_pi.sh --setup-camera` does steps 2 and 3 for you. Then reboot.

## 1. Connect it

- Use the 22-pin to 15-pin adapter cable that comes with the camera.
- Plug it into the **CAMERA** port (not DISPLAY), with the Pi powered off.

## 2. Enable the driver

In `/boot/firmware/config.txt`:

```
camera_auto_detect=0
dtoverlay=arducam-pivariety
```

The driver itself is already in the Raspberry Pi kernel, so no extra kernel module is needed.

## 3. Add a tuning file

libcamera looks for `arducam-pivariety.json` and errors out if it is missing. A generic
tuning file is enough for video streaming (colours are not calibrated):

```bash
sudo cp /usr/share/libcamera/ipa/rpi/vc4/uncalibrated.json \
        /usr/share/libcamera/ipa/rpi/vc4/arducam-pivariety.json
```

## 4. Reboot and test

```bash
sudo reboot
# after reboot:
dmesg | grep -i pivariety
rpicam-hello --list-cameras
rpicam-hello -n -t 3000
rpicam-still -n -t 2000 -o test.jpg
```

`dmesg` should show `arducam-pivariety ... firmware version`. `rpicam-hello` should list the
sensor with modes up to 1920x1200.

## Harmless messages

- `[read32] Failed to set I2C address`
- `no lux value found` / `No lux level found` (caused by the generic tuning file). Hide
  libcamera warnings with `LIBCAMERA_LOG_LEVELS='*:ERROR'`; the streaming script already does.
- `Failed to create egl preview` / `drm preview` on a headless Pi. Use `-n` (no preview).

## Video mode

The Pi 4's hardware H.264 encoder handles up to 1080p, so the default stream is 1280x720 at
30 fps. The sensor itself can do more (1920x1200), but that is beyond the hardware encoder.

## After `apt upgrade`

The tuning file is a manual copy, so check it is still there if the camera stops being detected:

```bash
ls /usr/share/libcamera/ipa/rpi/vc4/arducam-pivariety.json
```
