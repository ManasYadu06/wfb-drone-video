# Troubleshooting

Run either script with `--verbose` first. It shows the `wfb_tx` / `wfb_rx` stats and camera logs.

## No video at all

1. **Is the Pi actually sending?** With `--verbose`, `wfb_tx` prints `PKT` and `TX_ANT` lines once
   per second. `PKT` lines with all zeros mean no video is reaching `wfb_tx`; check the camera.
   Non-zero `TX_ANT` lines mean packets are being injected.
2. **Is the laptop receiving?** `wfb_rx --verbose` prints `PKT` lines. All zeros mean no frames
   are being received. Check the points below.
3. **Same channel?** Both cards must be on the same channel (default 36). The scripts verify this.
4. **Matching keys?** The Pi's `drone.key` and the laptop's `gs.key` must come from the same
   `wfb_keygen` run. If you generated new keys, copy the new `gs.key` to the laptop.
5. **Same link ID?** Both sides default to 7669206. If you changed `--link-id`, change it on both.
6. **Antennas and distance.** Attach and upright both antennas. For a bench test, keep the cards
   at least 1 to 2 m apart so the signal isn't overloading the receiver.

## `rpicam-hello` says "no cameras available"

See [camera-ar0234.md](camera-ar0234.md). In order: cable and CAMERA port, the overlay in
`config.txt`, then the tuning file. `dmesg | grep -i pivariety` tells you whether the kernel
sees the sensor.

## `wfb_tx` takes packets in but nothing is sent

The in-kernel driver may be claiming the card without supporting injection. This happened with
the AWUS036ACH (RTL8812AU) on kernel 6.18 (`rtw88_8812au`). Blacklist it and use the
out-of-tree driver:

```bash
echo "blacklist rtw88_8812au" | sudo tee /etc/modprobe.d/blacklist-rtw88-8812au.conf
sudo reboot
```

`ground/install_ground.sh` does this. The AWUS036ACM uses the in-kernel `mt76x2u` driver and
needs no extra driver.

## Driver build fails

Make sure the kernel headers match the running kernel: `ls /lib/modules/$(uname -r)/build`.
On a Raspberry Pi, install `linux-headers-rpi-v8` after a full upgrade and reboot.
A later kernel update can break the build again; DKMS rebuilds automatically, but the driver
source may need updating.

## The script says "no external Wi-Fi card found"

- Check the card is plugged in (a blue USB 3 port is best) and powered properly.
- `iw dev` should list it. If it lists nothing, the driver isn't loaded.
- If several cards are present, pass `--iface NAME`.

## Home Wi-Fi or SSH dropped

- The scripts refuse to touch the onboard Wi-Fi or an interface carrying your default route.
- Never run `airmon-ng check kill`. It stops NetworkManager.
- If the interface name swapped between `wlan0` and `wlan1` after a driver change, use the
  scripts' auto-detection (it goes by driver, not name), or pin names in udev by MAC address.

## Video is green, garbled, or stutters

- The receiver may have joined in the middle of a frame group. Wait a second (keyframes are sent
  every 15 frames by default), or restart the player.
- Lower the bitrate (`--bitrate 2500`) or use a shorter keyframe interval (`--intra 10`).
- A weak signal: check antennas, distance and obstructions.

## Camera stops working after `apt upgrade`

Check the tuning file is still in place:
`ls /usr/share/libcamera/ipa/rpi/vc4/arducam-pivariety.json`

## Service does not start at boot

```bash
systemctl status wfb-pi-tx
journalctl -u wfb-pi-tx -b
```

The card or camera may not be ready yet at boot. The service restarts itself every 5 seconds on
failure. Don't run the script by hand at the same time as the service.
