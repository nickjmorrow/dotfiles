#!/usr/bin/env python3
"""TESTED 2026-12-13 ON HIS iPHONE, AND IT DOES NOT OPEN APPS: a profile's bookmark shows the right picture and installs
in one go, but on an unmanaged phone iOS ignores TargetApplicationBundleIdentifier and loads the URL in a web view.
Tried: an https page with the app as target (web view, "can't open the page"); shortcuts://run-shortcut alone, the same
with com.apple.shortcuts as target, and headspace:// with the app as target (all a black web view). Kept for the
record and for a managed phone; today's bookmarks stay the ones Shortcuts adds.

All the iPhone bookmark icons as one configuration profile, so a new look is one install instead of forty
bookmarks re-added by hand.

  profile.py build [--images DIR] [--only Name,Name] [--mode target|shortcut|both] [--out FILE]
  profile.py send FILE      push it to the iPhone over Wi-Fi (pymobiledevice3). The phone then waits for him:
                            Settings > General > VPN & Device Management > the profile > Install, with his passcode.
  profile.py list           the profiles the iPhone has

A profile holds one web clip (a Home Screen bookmark with its own picture) per app in icons.json and per menu in the
private ~/.config/midnight-sun/icons.local.json. Images come from ios/png (today's look) or a look's folder
(looks/winter/iphone). Every payload keeps the same identifier from build to build, so installing a new build over the
old one replaces the pictures.

How a clip opens its app (--mode):
  target    names the app (TargetApplicationBundleIdentifier): iOS opens it directly. Menus have no app, so they
            always run their shortcut.
  shortcut  runs the shortcut of the same name (the ones icons.py builds), as today's bookmarks do.
  both      one of each per app, labelled "… A" (target) and "… B" (shortcut): for trying one app before the lot.
Nothing here installs anything by itself, and nothing is written outside ios/profile/ (git-ignored)."""
import argparse
import json
import pathlib
import plistlib
import subprocess
import sys
import tempfile
import urllib.parse
import uuid

HERE = pathlib.Path(__file__).resolve().parent
LOCAL = pathlib.Path.home() / ".config/midnight-sun/icons.local.json"
ROOT_ID = "sun.midnight.icons"
NS = uuid.UUID("6f0c1b1e-5a56-4d0b-9a3e-2f1d6c0a7e11")
PMD = pathlib.Path.home() / ".local/share/uv/tools/pymobiledevice3/bin/pymobiledevice3"
UDID = pathlib.Path.home() / ".config/midnight-sun/iphone-udid"  # private: his phone's id, one line


def entries():
    apps = json.loads((HERE / "icons.json").read_text()).get("apps", [])
    local = json.loads(LOCAL.read_text()) if LOCAL.exists() else {}
    return apps + local.get("apps", []), local.get("menus", [])


def icon(path, side=256):
    with tempfile.NamedTemporaryFile(suffix=".png") as t:
        subprocess.run(["sips", "-Z", str(side), str(path), "--out", t.name], check=True, capture_output=True)
        return pathlib.Path(t.name).read_bytes()


def clip(name, label, image, url, target=None, kind=""):
    slug = "".join(c for c in name.lower() if c.isalnum()) + kind
    p = {"PayloadType": "com.apple.webClip.managed", "PayloadVersion": 1,
         "PayloadIdentifier": f"{ROOT_ID}.{slug}", "PayloadUUID": str(uuid.uuid5(NS, slug)).upper(),
         "PayloadDisplayName": label, "Label": label, "URL": url, "Icon": image,
         "IsRemovable": True, "FullScreen": True, "Precomposed": True, "IgnoreManifestScope": True}
    if target:
        p["TargetApplicationBundleIdentifier"] = target
    return p


def run_url(name):
    return "shortcuts://run-shortcut?name=" + urllib.parse.quote(name)


def build(a):
    images = pathlib.Path(a.images)
    only = set(a.only.split(",")) if a.only else None
    apps, menus = entries()
    clips, missing = [], []
    for app in apps:
        name = app["name"]
        if only and name not in only:
            continue
        f = images / f"{name}.png"
        if not f.exists():
            missing.append(name)
            continue
        png = icon(f)
        if a.mode in ("target", "both"):
            # the URL is handed to the named app; a bare https page it doesn't own is ignored and the app just opens
            # tried 2026-12-13: a target with an https page the app doesn't own opened the page in a web view, not the app.
            # So the shortcut's own URL is handed straight to Shortcuts, which runs it; an app with a known URL scheme
            # ("scheme" in icons.json) is handed that instead.
            if app.get("scheme"):
                clips.append(clip(name, name + (" A" if a.mode == "both" else ""), png, app["scheme"], app["bundle"], "a" if a.mode == "both" else ""))
            if a.mode == "target" and not app.get("scheme") or a.mode == "both":
                clips.append(clip(name, name + (" C" if a.mode == "both" else ""), png, run_url(name), "com.apple.shortcuts", "c" if a.mode == "both" else ""))
        if a.mode in ("shortcut", "both"):
            clips.append(clip(name, name + (" B" if a.mode == "both" else ""), png, run_url(name), None, "b" if a.mode == "both" else ""))
    for menu in menus:
        name = menu["name"]
        if only and name not in only:
            continue
        f = images / f"{name}.png"
        if not f.exists():
            missing.append(name)
            continue
        clips.append(clip(name, name, icon(f), run_url(name)))
    test = a.mode == "both" or bool(only)
    ident = ROOT_ID + (".test" if test else "")
    profile = {"PayloadType": "Configuration", "PayloadVersion": 1, "PayloadIdentifier": ident,
               "PayloadUUID": str(uuid.uuid5(NS, ident)).upper(),
               "PayloadDisplayName": "Midnight Sun icons" + (" (test)" if test else ""),
               "PayloadDescription": "Home Screen bookmarks for his apps, drawn as Midnight Sun plates.",
               "PayloadRemovalDisallowed": False, "PayloadContent": clips}
    out = pathlib.Path(a.out or HERE / "ios/profile" / ("test.mobileconfig" if test else "icons.mobileconfig"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(plistlib.dumps(profile))
    print(f"{out}: {len(clips)} bookmarks, {out.stat().st_size // 1024} KB" + (f"; no image for: {', '.join(missing)}" if missing else ""))


def device(args):
    """Runs a pymobiledevice3 profile command through a fresh Wi-Fi tunnel (as device-layout's bin/sbrun.sh does)."""
    with tempfile.NamedTemporaryFile("r") as t:
        if not UDID.exists():
            sys.exit(f"put the iPhone's UDID in {UDID}")
        tunnel = subprocess.Popen([str(PMD), "remote", "start-tunnel", "--native", "--udid", UDID.read_text().strip(), "--script-mode"],
                                  stdout=open(t.name, "w"), stderr=subprocess.DEVNULL)
        try:
            import time
            for _ in range(40):
                if pathlib.Path(t.name).stat().st_size:
                    break
                time.sleep(0.5)
            where = pathlib.Path(t.name).read_text().split()
            if len(where) < 2:
                sys.exit("no tunnel to the iPhone (same Wi-Fi, awake?)")
            return subprocess.run([str(PMD), "profile", *args, "--rsd", where[0], where[1]]).returncode
        finally:
            tunnel.kill()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--images", default=str(HERE / "ios/png"))
    b.add_argument("--only")
    b.add_argument("--mode", choices=("target", "shortcut", "both"), default="target")
    b.add_argument("--out")
    s = sub.add_parser("send")
    s.add_argument("file")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "build":
        build(a)
    elif a.cmd == "send":
        sys.exit(device(["install", a.file]))
    else:
        sys.exit(device(["list"]))


if __name__ == "__main__":
    main()
