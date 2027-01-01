# wfb-drone-video

Low-latency, one-way HD video link from a Raspberry Pi drone to an Ubuntu laptop,
using [Wifibroadcast (wfb-ng)](https://github.com/svpcom/wfb-ng) and Alfa USB Wi-Fi cards.

Two scripts do the work:

- `pi/wfb_pi_tx.py` (drone): sets the Alfa card to monitor mode, starts `wfb_tx`, and streams the camera.
- `ground/wfb_gs_rx.py` (laptop): sets the Alfa card to monitor mode, starts `wfb_rx`, and opens the video window.

## How it works

```
 DRONE (Raspberry Pi 4)                                      GROUND (Ubuntu laptop)
 ─────────────────────                                       ──────────────────────
 Camera (CSI)                                                 video window
   └─ rpicam-vid (hardware H.264)                               ▲
        └─ GStreamer (RTP) ─ UDP 5600 ─► wfb_tx                 │ UDP 5600
                                           └─ Alfa card ~~~ 5 GHz ch 36 ~~~► Alfa card ─► wfb_rx
                                              (monitor mode, raw injection)   (monitor mode)
                                              encrypted + forward error correction
```

It is not a normal Wi-Fi connection. There is no association, no acknowledgement and no
retransmission. The drone injects encrypted packets with extra error-correction data
(8 data + 4 parity), and the ground side rebuilds whatever was lost. A weak signal shows up
as a few glitchy frames instead of a long freeze, and nothing has to reconnect.

Your normal Wi-Fi stays free: the Pi keeps its onboard Wi-Fi for SSH, and the laptop keeps
its internal Wi-Fi for internet.

## Hardware this was built on

| Side | Hardware |
|---|---|
| Drone | Raspberry Pi 4, Raspberry Pi OS Trixie (64-bit), Alfa AWUS036ACM (in-kernel `mt76x2u` driver) |
| Camera | Arducam 2.3 MP AR0234 global shutter (Pivariety, CSI) |
| Ground | Ubuntu laptop, Alfa AWUS036ACH (RTL8812AU, out-of-tree driver) |

The scripts auto-detect the external card, so other monitor-mode / injection capable
cards should work too. The laptop's built-in Wi-Fi cannot receive the stream.

## Repo layout

```
wfb-drone-video/
├── README.md
├── LICENSE
├── .gitignore
├── pi/
│   ├── wfb_pi_tx.py         # run on the drone
│   └── install_pi.sh        # packages, wfb-ng build, keys, optional camera setup + autostart
├── ground/
│   ├── wfb_gs_rx.py         # run on the laptop
│   └── install_ground.sh    # packages, wfb-ng build, RTL8812AU driver
└── docs/
    ├── camera-ar0234.md     # Arducam AR0234 setup notes
    └── troubleshooting.md
```

## Installation

### 1. Drone Raspberry Pi

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/wfb-drone-video.git
cd wfb-drone-video
bash pi/install_pi.sh --setup-camera
sudo reboot
```

- `--setup-camera` enables the Arducam AR0234 (see [docs/camera-ar0234.md](docs/camera-ar0234.md)). Leave it out if you use another camera.
- After the reboot, check the camera: `rpicam-hello --list-cameras`
- The script builds wfb-ng into `~/wfb-ng` and creates the key pair there (`drone.key`, `gs.key`).

### 2. Ground-station laptop

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/wfb-drone-video.git
cd wfb-drone-video
bash ground/install_ground.sh
```

Then copy the ground key from the Pi, and reboot the laptop so the driver loads:

```bash
scp pi@<pi-ip>:~/wfb-ng/gs.key ~/wfb-ng/gs.key
sudo reboot
```

If the ground card is an AWUS036ACM, run `bash ground/install_ground.sh --no-driver`.

## Running

Start the Pi first, then the laptop. Both cards must be on the same channel (default 36).

```bash
# Drone (Pi)
sudo python3 pi/wfb_pi_tx.py

# Ground (laptop, as your normal user, NOT with sudo)
python3 ground/wfb_gs_rx.py
```

Stop either with Ctrl+C. The laptop script also stops when you close the video window.

### Start at boot (drone)

```bash
bash pi/install_pi.sh --service
sudo systemctl start wfb-pi-tx
journalctl -u wfb-pi-tx -f
```

Don't run the script by hand while the service is running. Stop it first with
`sudo systemctl stop wfb-pi-tx`.

## Options

Both scripts accept `--help`. The most useful options:

| Option | Where | Meaning |
|---|---|---|
| `--iface NAME` | both | Use this interface instead of auto-detecting |
| `--channel N` | both | 5 GHz channel (default 36). Must match on both sides |
| `--link-id N` | both | Link ID (default 7669206). Must match on both sides |
| `--bitrate KBIT` | Pi | Video bitrate in kbit/s (default 4000) |
| `--width`, `--height`, `--fps` | Pi | Video mode (default 1280x720 at 30 fps) |
| `--txpower DBM` | Pi | Set transmit power |
| `--verbose` | both | Show `wfb_tx` / `wfb_rx` stats and camera logs |
| `--dry-run` | both | Print what would be done, change nothing |
| `--restore` | ground | Put the card back to normal Wi-Fi mode on exit |

## Keys

`wfb_keygen` creates `drone.key` (stays on the Pi) and `gs.key` (goes to the laptop). The two
must come from the same run. **Never commit `*.key` files.** They live in `~/wfb-ng`,
outside this repo, and `.gitignore` also blocks them.

## Safety notes

- The scripts refuse to put your normal Wi-Fi (the onboard `brcmfmac` chip on the Pi, or any
  interface carrying your default route on the laptop) into monitor mode, so SSH and internet stay up.
- Don't run `airmon-ng check kill`. It stops NetworkManager and drops your SSH session.
- Allowed channels and transmit power depend on your country. Check your local rules before flying.
- This is a one-way video link. Use a separate link for control and telemetry.

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md).

## Credits

- [wfb-ng](https://github.com/svpcom/wfb-ng) by svpcom
- [8812au-20210820](https://github.com/morrownr/8812au-20210820) driver by morrownr

## License

MIT, see [LICENSE](LICENSE).
