"""Updates from GitHub: The Curator checks holodeck-overflow/the-curator for a newer release, and on your
say-so swaps in the new code. Only the app's own code is ever replaced; your settings and keys, profiles,
playlists, listening log, knowledge base, lyrics, downloads and music are never touched. The code it
replaces is kept in backup/, so an update can be undone by copying those files back.

Data from older versions is brought up to date by migrate(), which runs once per data version at startup.
"""
import io
import json
import re
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

from net import UA, urlopen

REPO = "holodeck-overflow/the-curator"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
# what an update may replace, relative to the Curator folder: code only, never data
CODE = re.compile(r"^(?:[a-z_]+\.py|curator\.html|Start curator\.bat|certs/cacert\.pem|"
                  r"app/launcher\.py|app/Build Curator app\.bat|app/curator\.ico|README\.md|LICENSE)$")
_cache = {"at": 0, "data": None}


def numbers(v):
    """'v2026.12.17.1' or '2026-12-17.1' -> (2026, 12, 17, 1), for comparing versions."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))


def latest(force=False):
    """The newest release on GitHub ({version, notes, zip}), checked at most once an hour; None if unknown."""
    if not force and time.time() - _cache["at"] < 3600:
        return _cache["data"]
    _cache["at"] = time.time()
    try:
        req = urllib.request.Request(API, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
        with urlopen(req, timeout=10) as r:
            rel = json.loads(r.read().decode("utf-8"))
        asset = next((a["browser_download_url"] for a in rel.get("assets") or [] if a.get("name", "").endswith(".zip")), "")
        apk = next((a["browser_download_url"] for a in rel.get("assets") or [] if a.get("name", "").endswith(".apk")), "")
        _cache["data"] = {"version": rel.get("tag_name", "").lstrip("v"), "notes": (rel.get("body") or "")[:2000],
                          "zip": asset or rel.get("zipball_url", ""), "url": rel.get("html_url", ""), "apk": apk}
    except Exception:
        _cache["data"] = None
    return _cache["data"]


def status(current):
    rel = latest()
    newer = bool(rel and rel["version"] and numbers(rel["version"]) > numbers(current))
    return {"current": current, "latest": rel["version"] if rel else "", "newer": newer,
            "notes": rel["notes"] if rel and newer else "", "url": rel["url"] if rel else ""}


def apply(here, current):
    """Download the newest release and put its code in place. The server restarts itself when the files change
    (once nothing is playing), and the page reloads itself after that."""
    here = Path(here)
    rel = latest(force=True)
    if not rel or numbers(rel["version"]) <= numbers(current):
        raise ValueError("You already have the newest version.")
    req = urllib.request.Request(rel["zip"], headers={"User-Agent": UA})
    with urlopen(req, timeout=60) as r:
        data = r.read(200_000_000)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/")]
    root = ""                                   # GitHub's zips put everything in one top folder
    if names and all("/" in n for n in names):
        root = names[0].split("/", 1)[0] + "/"
    files = {n[len(root):]: n for n in names if n.startswith(root) and CODE.match(n[len(root):])}
    if "server.py" not in files:
        raise ValueError("That release doesn't look like The Curator.")
    for rel_name, zname in files.items():       # only code that parses goes in
        if rel_name.endswith(".py"):
            compile(z.read(zname).decode("utf-8"), rel_name, "exec")
    keep = here / "backup" / f"before-update-{current}"
    keep.mkdir(parents=True, exist_ok=True)
    for rel_name in files:
        old = here / rel_name
        if old.is_file():
            (keep / rel_name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, keep / rel_name)
    # everything but server.py first, server.py last: its change is what starts the restart
    for rel_name in sorted(files, key=lambda n: n == "server.py"):
        dest = here / rel_name
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".new")
        tmp.write_bytes(z.read(files[rel_name]))
        tmp.replace(dest)
    return {"updated": rel["version"], "files": len(files), "backup": str(keep)}


def apk(current):
    """On a phone: the newest release's app file, for Android to install over this one."""
    rel = latest(force=True)
    if not rel or numbers(rel["version"]) <= numbers(current):
        raise ValueError("You already have the newest version.")
    if not rel.get("apk"):
        raise ValueError("That release has no Android app attached yet.")
    return {"updated": rel["version"], "apk": rel["apk"]}


# ---------------- bringing data from older versions up to date
# Each step: (data version it brings things to, what it does). Add new steps at the end; never change old ones.
def _m1(here, settings):
    """Data version 1: the starting point for published versions. Nothing to change."""


MIGRATIONS = [(1, _m1)]


def migrate(here, settings, save):
    """Run every step newer than the data version this PC has, in order, then record the new data version."""
    have = int(settings().get("data_version") or 0)
    for v, step in MIGRATIONS:
        if v > have:
            step(Path(here), settings)
            save(data_version=v)
            have = v
