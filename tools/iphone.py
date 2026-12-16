#!/usr/bin/env python3
"""
Play with BatchwiseLab on a simulated iPhone (a Mac with Xcode installed).

    python tools/iphone.py                       # the pretend shop on an iPhone 18 Pro
    python tools/iphone.py --device "iPhone 17"  # pick another simulated iPhone
    python tools/iphone.py --list                # see which iPhones you have
    python tools/iphone.py --real                # your real Etsy shop instead

It starts BatchwiseLab on this Mac, starts the iPhone Simulator, and opens BatchwiseLab in
the simulated iPhone's Safari. The simulated iPhone shares this Mac's network, so it
can reach BatchwiseLab at localhost. Tip: in Safari, Share > Add to Home Screen gives
BatchwiseLab its own icon and opens it full screen, like an app.

Press Ctrl+C here to stop BatchwiseLab. The Simulator stays open.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import etsy_web  # noqa: E402

PREFERRED = ["iPhone 18 Pro", "iPhone 18", "iPhone 17 Pro", "iPhone 17"]


def simctl(*args, check=True):
    return subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, check=check)


def iphones():
    """Every simulated iPhone that's installed, newest iOS last: [(name, udid, state)]."""
    try:
        out = simctl("list", "devices", "available", "-j").stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        sys.exit("The iPhone Simulator isn't available. Install Xcode from the Mac App Store, "
                 "open it once, then try again.")
    found = []
    for runtime, devices in sorted(json.loads(out)["devices"].items()):
        if "iOS" not in runtime:
            continue
        found += [(d["name"], d["udid"], d["state"]) for d in devices if d["name"].startswith("iPhone")]
    return found


def pick(name):
    phones = iphones()
    if not phones:
        sys.exit("No simulated iPhones found. In Xcode: Window > Devices and Simulators, add one.")
    for wanted in ([name] if name else PREFERRED):
        matches = [p for p in phones if p[0] == wanted]
        if matches:
            return matches[-1]
    if name:
        sys.exit(f'No simulated iPhone called "{name}". Run with --list to see the ones you have.')
    return phones[-1]


def show_simulator(udid):
    """Bring up the window that shows the simulated iPhone: the classic Simulator app,
    or DeviceHub in newer versions of Xcode."""
    for bundle in ("com.apple.iphonesimulator", "com.apple.dt.Devices"):
        args = ["open", "-b", bundle] + (["--args", "-CurrentDeviceUDID", udid] if bundle.endswith("simulator") else [])
        if subprocess.run(args, capture_output=True).returncode == 0:
            return
    print("Couldn't open the Simulator window: open Xcode, then Window > Devices and Simulators.", flush=True)


def wait_for(port, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    ap = argparse.ArgumentParser(description="Open BatchwiseLab on a simulated iPhone.")
    ap.add_argument("--device", help='which simulated iPhone, e.g. "iPhone 18 Pro"')
    ap.add_argument("--real", action="store_true", help="use your real Etsy shop, not the pretend one")
    ap.add_argument("--port", type=int, help="port for BatchwiseLab (default 8095)")
    ap.add_argument("--list", action="store_true", help="list the simulated iPhones and stop")
    ap.add_argument("--demo-folder", help="keep the pretend shop in this folder (default demo/)")
    args = ap.parse_args()

    if args.list:
        for name, udid, state in iphones():
            print(f"{name:28} {state:10} {udid}")
        return

    name, udid, state = pick(args.device)
    print(f"Starting the {name} simulator...", flush=True)
    if state != "Booted":
        simctl("boot", udid, check=False)
    show_simulator(udid)
    simctl("bootstatus", udid, "-b", check=False)

    port = args.port or etsy_web.free_port()
    url = f"http://localhost:{port}/"

    def open_on_iphone():
        if wait_for(port):
            simctl("openurl", udid, url, check=False)
            print(f"Opened {url} on the {name}.", flush=True)

    threading.Thread(target=open_on_iphone, daemon=True).start()
    shop = [] if args.real else ["--demo", *(["--demo-folder", args.demo_folder] if args.demo_folder else [])]
    etsy_web.main([*shop, "--no-browser", "--port", str(port)])


if __name__ == "__main__":
    main()
