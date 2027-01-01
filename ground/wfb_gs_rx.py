#!/usr/bin/env python3
"""
wfb_gs_rx.py - one-command video receiver for the Ubuntu laptop (ground station).

What it does, in order:
  1. finds the Alfa card (AWUS036ACH / similar) - never your internal Wi-Fi,
  2. keeps NetworkManager away from it and puts it in monitor mode on channel 36,
  3. starts wfb_rx (as root, via sudo) and a GStreamer player (as you, so it can
     open a window on your desktop),
  4. cleans up on Ctrl+C or when the player window is closed.

Run it as your normal user (NOT with sudo); it asks for your sudo password once.

Usage:
    python3 wfb_gs_rx.py              # normal run
    python3 wfb_gs_rx.py --verbose    # also show wfb_rx packet stats
    python3 wfb_gs_rx.py --dry-run    # print what it would do, change nothing
    python3 wfb_gs_rx.py --help       # all options
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

DRY = False
PROCS = []
KNOWN_DRIVER_PARTS = ("8812", "88xx", "mt76")  # RTL8812AU (ACH) and MT7612U (ACM)


def log(msg):
    print(f"[wfb-rx] {msg}", flush=True)


def die(msg):
    print(f"[wfb-rx] ERROR: {msg}", file=sys.stderr, flush=True)
    cleanup()
    sys.exit(1)


def run(cmd, check=True, sudo=True):
    cmd = (["sudo"] if sudo and os.geteuid() != 0 else []) + list(map(str, cmd))
    log("$ " + " ".join(cmd))
    if DRY:
        return ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        if check:
            die(f"'{cmd[0]}' not found. Install it first.")
        return ""
    if r.returncode != 0 and check:
        die(f"command failed: {' '.join(cmd)}\n{r.stderr.strip()}")
    return r.stdout


def spawn(cmd, **kw):
    log("$ " + " ".join(map(str, cmd)))
    if DRY:
        return None
    p = subprocess.Popen(cmd, **kw)
    PROCS.append(p)
    return p


def cleanup():
    for p in reversed(PROCS):
        if p.poll() is None:
            p.terminate()
    deadline = time.time() + 3
    for p in PROCS:
        while p.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if p.poll() is None:
            p.kill()
    PROCS.clear()


def wireless_ifaces():
    res = []
    base = Path("/sys/class/net")
    if not base.exists():
        return res
    for p in sorted(base.iterdir()):
        if not (p / "phy80211").exists():
            continue
        drv = p / "device" / "driver"
        driver = os.path.basename(os.readlink(drv)) if drv.is_symlink() else "?"
        mac = (p / "address").read_text().strip() if (p / "address").exists() else "?"
        res.append((p.name, driver, mac))
    return res


def default_route_ifaces():
    out = subprocess.run(["ip", "-o", "route", "show", "default"],
                         capture_output=True, text=True).stdout
    found = set()
    for line in out.splitlines():
        parts = line.split()
        if "dev" in parts:
            found.add(parts[parts.index("dev") + 1])
    return found


def pick_iface(args):
    ifaces = wireless_ifaces()
    avoid = default_route_ifaces()
    if args.iface:
        if args.iface in avoid and not args.force:
            die(f"{args.iface} carries your default route (your internet/SSH). "
                "Refusing to put it in monitor mode (use --force to override).")
        return args.iface
    cands = [(n, d, m) for n, d, m in ifaces
             if n not in avoid and any(s in d.lower() for s in KNOWN_DRIVER_PARTS)]
    if len(cands) == 1:
        log(f"using {cands[0][0]} (driver {cands[0][1]}, mac {cands[0][2]})")
        return cands[0][0]
    if not cands:
        listing = "\n".join(f"  {n}  driver={d}" for n, d, _ in ifaces) or "  (none)"
        die("no Alfa card found. Is the driver installed and the card plugged in?\n"
            f"Wireless interfaces seen:\n{listing}\nOr pass --iface NAME.")
    listing = "\n".join(f"  {n}  driver={d}  mac={m}" for n, d, m in cands)
    die(f"more than one candidate card, pass --iface NAME:\n{listing}")


def setup_monitor(iface, channel):
    run(["rfkill", "unblock", "wifi"], check=False)
    run(["nmcli", "device", "set", iface, "managed", "no"], check=False)
    run(["ip", "link", "set", iface, "down"])
    run(["iw", "dev", iface, "set", "type", "monitor"])
    run(["ip", "link", "set", iface, "up"])
    run(["iw", "dev", iface, "set", "channel", str(channel), "HT20"])
    if DRY:
        return
    info = run(["iw", "dev", iface, "info"], sudo=False)
    if "type monitor" not in info:
        die(f"{iface} did not enter monitor mode:\n{info}")
    if f"channel {channel}" not in info:
        die(f"{iface} is not on channel {channel}:\n{info}")
    log(f"{iface} is in monitor mode on channel {channel}")


def restore_iface(iface):
    run(["ip", "link", "set", iface, "down"], check=False)
    run(["iw", "dev", iface, "set", "type", "managed"], check=False)
    run(["ip", "link", "set", iface, "up"], check=False)
    run(["nmcli", "device", "set", iface, "managed", "yes"], check=False)


def parse_args():
    ap = argparse.ArgumentParser(description="Ground-station wifibroadcast video receiver")
    ap.add_argument("--iface", help="Alfa interface name (default: auto-detect)")
    ap.add_argument("--channel", type=int, default=36)
    ap.add_argument("--wfb-dir", default="~/wfb-ng", help="folder with wfb_rx and gs.key")
    ap.add_argument("--key", default="gs.key")
    ap.add_argument("--port", type=int, default=5600, help="local UDP port for the player")
    ap.add_argument("--link-id", type=int, default=7669206)
    ap.add_argument("--no-player", action="store_true", help="only run wfb_rx")
    ap.add_argument("--restore", action="store_true",
                    help="on exit, put the card back into normal (managed) mode")
    ap.add_argument("--verbose", action="store_true", help="show wfb_rx packet stats")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    return ap.parse_args()


def main():
    global DRY
    args = parse_args()
    DRY = args.dry_run

    if os.geteuid() == 0 and not DRY:
        die("run this as your normal user, not with sudo (the video window needs "
            "your desktop session). It will ask for sudo itself.")

    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))

    wfb_dir = Path(args.wfb_dir).expanduser()
    if not DRY:
        if not (wfb_dir / "wfb_rx").exists():
            die(f"{wfb_dir}/wfb_rx not found. Build it with 'make all_bin' or use --wfb-dir.")
        if not (wfb_dir / args.key).exists():
            die(f"{wfb_dir / args.key} not found. Copy gs.key from the Pi "
                "(scp pi@<pi-ip>:~/wfb-ng/gs.key ~/wfb-ng/).")
        if not args.no_player and not shutil.which("gst-launch-1.0"):
            die("gst-launch-1.0 not found. sudo apt install gstreamer1.0-tools "
                "gstreamer1.0-plugins-base gstreamer1.0-plugins-good "
                "gstreamer1.0-plugins-bad gstreamer1.0-libav")
        subprocess.run(["sudo", "-v"])  # ask for the password once, up front

    iface = args.iface if DRY and args.iface else pick_iface(args)
    out = None if args.verbose else subprocess.DEVNULL

    try:
        setup_monitor(iface, args.channel)
        rx_cmd = ["sudo", str(wfb_dir / "wfb_rx"), "-p", "0", "-c", "127.0.0.1",
                  "-u", str(args.port), "-K", str(wfb_dir / args.key),
                  "-i", str(args.link_id), iface]
        rx = spawn(rx_cmd, cwd=str(wfb_dir), stdout=out, stderr=out)
        time.sleep(1)
        if rx and rx.poll() is not None:
            die("wfb_rx exited right away. Re-run with --verbose to see why.")

        player = None
        if not args.no_player:
            play_cmd = ["gst-launch-1.0", "-q", "udpsrc", f"port={args.port}",
                        "caps=application/x-rtp,media=video,clock-rate=90000,"
                        "encoding-name=H264,payload=96",
                        "!", "rtph264depay", "!", "h264parse", "!", "avdec_h264",
                        "!", "videoconvert", "!", "autovideosink", "sync=false"]
            player = spawn(play_cmd)
        if DRY:
            log("dry run finished, nothing was changed")
            return
        log(f"receiving on channel {args.channel}. Close the video window or press Ctrl+C to stop.")
        while True:
            time.sleep(1)
            if rx.poll() is not None:
                die("wfb_rx stopped. Re-run with --verbose to see why.")
            if player is not None and player.poll() is not None:
                log("player closed")
                break
    except KeyboardInterrupt:
        log("stopping")
    finally:
        cleanup()
        if args.restore and not DRY:
            restore_iface(iface)


if __name__ == "__main__":
    main()
