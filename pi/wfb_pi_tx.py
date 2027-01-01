#!/usr/bin/env python3
"""
wfb_pi_tx.py - one-command video transmitter for the drone Raspberry Pi.

What it does, in order:
  1. finds the Alfa card (anything that is not the onboard brcmfmac Wi-Fi),
  2. puts it in monitor mode on the chosen channel (default 36),
  3. starts wfb_tx,
  4. starts rpicam-vid -> GStreamer (RTP) -> UDP 5600 -> wfb_tx,
  5. restarts the camera pipeline if it dies, and cleans up on Ctrl+C.

Your home Wi-Fi (onboard wlan0) is never touched.

Usage:
    sudo python3 wfb_pi_tx.py              # normal run
    sudo python3 wfb_pi_tx.py --verbose    # show wfb_tx stats and camera logs
    sudo python3 wfb_pi_tx.py --dry-run    # print what it would do, change nothing
    sudo python3 wfb_pi_tx.py --help       # all options
"""
import argparse
import os
import pwd
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

DRY = False
PROCS = []


def log(msg):
    print(f"[wfb-tx] {msg}", flush=True)


def die(msg):
    print(f"[wfb-tx] ERROR: {msg}", file=sys.stderr, flush=True)
    cleanup()
    sys.exit(1)


def run(cmd, check=True):
    """Run a short command and return its stdout."""
    log("$ " + " ".join(map(str, cmd)))
    if DRY:
        return ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        if check:
            die(f"'{cmd[0]}' not found. Install it first.")
        return ""
    if r.returncode != 0 and check:
        die(f"command failed: {' '.join(map(str, cmd))}\n{r.stderr.strip()}")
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


def user_home():
    name = os.environ.get("SUDO_USER")
    if name:
        try:
            return Path(pwd.getpwnam(name).pw_dir)
        except KeyError:
            pass
    return Path.home()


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
        for name, driver, _ in ifaces:
            if name == args.iface:
                if (driver == "brcmfmac" or name in avoid) and not args.force:
                    die(f"{name} looks like your normal Wi-Fi (driver {driver}). "
                        "Refusing to put it in monitor mode (use --force to override).")
        return args.iface
    cands = [(n, d, m) for n, d, m in ifaces if d != "brcmfmac" and n not in avoid]
    if len(cands) == 1:
        log(f"using {cands[0][0]} (driver {cands[0][1]}, mac {cands[0][2]})")
        return cands[0][0]
    if not cands:
        die("no external Wi-Fi card found. Is the Alfa plugged in? "
            "Check with: iw dev   (or pass --iface NAME)")
    listing = "\n".join(f"  {n}  driver={d}  mac={m}" for n, d, m in cands)
    die(f"more than one candidate card, pass --iface NAME:\n{listing}")


def setup_monitor(iface, channel, txpower):
    run(["rfkill", "unblock", "wifi"], check=False)
    run(["nmcli", "device", "set", iface, "managed", "no"], check=False)
    run(["ip", "link", "set", iface, "down"])
    run(["iw", "dev", iface, "set", "type", "monitor"])
    run(["ip", "link", "set", iface, "up"])
    run(["iw", "dev", iface, "set", "channel", str(channel), "HT20"])
    if txpower is not None:
        run(["iw", "dev", iface, "set", "txpower", "fixed", str(int(txpower * 100))],
            check=False)
    if DRY:
        return
    info = run(["iw", "dev", iface, "info"])
    if "type monitor" not in info:
        die(f"{iface} did not enter monitor mode:\n{info}")
    if f"channel {channel}" not in info:
        die(f"{iface} is not on channel {channel}:\n{info}")
    log(f"{iface} is in monitor mode on channel {channel}")


def start_tx(args, iface, wfb_dir, out):
    key = wfb_dir / args.key
    cmd = [str(wfb_dir / "wfb_tx"), "-p", "0", "-u", str(args.port), "-K", str(key),
           "-k", str(args.fec_k), "-n", str(args.fec_n), "-i", str(args.link_id),
           "-M", str(args.mcs), "-B", "20", iface]
    return spawn(cmd, cwd=str(wfb_dir), stdout=out, stderr=out)


def start_camera(args, cam_bin, out):
    cam_cmd = [cam_bin, "-n", "-t", "0",
               "--width", str(args.width), "--height", str(args.height),
               "--framerate", str(args.fps), "--codec", "h264", "--inline",
               "--intra", str(args.intra), "--bitrate", str(args.bitrate * 1000),
               "--flush", "-o", "-"]
    gst_cmd = ["gst-launch-1.0", "-q", "fdsrc", "!", "h264parse", "config-interval=-1",
               "!", "rtph264pay", "pt=96", "config-interval=1", "mtu=1400",
               "!", "udpsink", "host=127.0.0.1", f"port={args.port}"]
    env = dict(os.environ, LIBCAMERA_LOG_LEVELS="*:ERROR")
    cam = spawn(cam_cmd, stdout=subprocess.PIPE, stderr=out, env=env)
    gst = spawn(gst_cmd, stdin=cam.stdout if cam else None, stdout=out, stderr=out)
    if cam:
        cam.stdout.close()
    return cam, gst


def stop_procs(procs):
    for p in procs:
        if p and p.poll() is None:
            p.terminate()
    for p in procs:
        if p:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        if p in PROCS:
            PROCS.remove(p)


def parse_args():
    ap = argparse.ArgumentParser(description="Drone-side wifibroadcast video transmitter")
    ap.add_argument("--iface", help="Alfa interface name (default: auto-detect)")
    ap.add_argument("--channel", type=int, default=36)
    ap.add_argument("--txpower", type=float, help="TX power in dBm (optional)")
    ap.add_argument("--wfb-dir", help="folder with wfb_tx and the key (default ~/wfb-ng)")
    ap.add_argument("--key", default="drone.key")
    ap.add_argument("--port", type=int, default=5600, help="local UDP port into wfb_tx")
    ap.add_argument("--link-id", type=int, default=7669206)
    ap.add_argument("--fec-k", type=int, default=8)
    ap.add_argument("--fec-n", type=int, default=12)
    ap.add_argument("--mcs", type=int, default=1)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--bitrate", type=int, default=4000, help="video bitrate in kbit/s")
    ap.add_argument("--intra", type=int, default=15, help="keyframe interval in frames")
    ap.add_argument("--verbose", action="store_true", help="show wfb_tx stats and camera logs")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    return ap.parse_args()


def main():
    global DRY
    args = parse_args()
    DRY = args.dry_run

    if os.geteuid() != 0 and not DRY:
        os.execvp("sudo", ["sudo", sys.executable, os.path.abspath(__file__), *sys.argv[1:]])

    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))

    wfb_dir = Path(args.wfb_dir).expanduser() if args.wfb_dir else user_home() / "wfb-ng"
    if not DRY:
        if not (wfb_dir / "wfb_tx").exists():
            die(f"{wfb_dir}/wfb_tx not found. Build it with 'make all_bin' or use --wfb-dir.")
        if not (wfb_dir / args.key).exists():
            die(f"{wfb_dir / args.key} not found. Run ./wfb_keygen in {wfb_dir}.")
    cam_bin = shutil.which("rpicam-vid") or shutil.which("libcamera-vid")
    if not cam_bin and not DRY:
        die("rpicam-vid not found.")
    cam_bin = cam_bin or "rpicam-vid"
    if not shutil.which("gst-launch-1.0") and not DRY:
        die("gst-launch-1.0 not found. sudo apt install gstreamer1.0-tools "
            "gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad")

    iface = args.iface if DRY and args.iface else pick_iface(args)
    out = None if args.verbose else subprocess.DEVNULL

    try:
        setup_monitor(iface, args.channel, args.txpower)
        tx = start_tx(args, iface, wfb_dir, out)
        time.sleep(1)
        if tx and tx.poll() is not None:
            die("wfb_tx exited right away. Re-run with --verbose to see why.")
        cam, gst = start_camera(args, cam_bin, out)
        if DRY:
            log("dry run finished, nothing was changed")
            return
        log(f"streaming {args.width}x{args.height}@{args.fps} at {args.bitrate} kbit/s "
            f"on channel {args.channel}. Ctrl+C to stop.")
        while True:
            time.sleep(1)
            if tx.poll() is not None:
                die("wfb_tx stopped. Re-run with --verbose to see why.")
            if cam.poll() is not None or gst.poll() is not None:
                log("camera pipeline stopped, restarting in 2 s ...")
                stop_procs([cam, gst])
                time.sleep(2)
                cam, gst = start_camera(args, cam_bin, out)
    except KeyboardInterrupt:
        log("stopping")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
