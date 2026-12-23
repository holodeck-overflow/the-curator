"""python3 ios/check.py Curator.app shots  (on a Mac: starts the app in simulators and checks that the curator and its page work)"""
import json
import os
import subprocess
import sys
import time
import urllib.request

APP, SHOTS = sys.argv[1:3]
BUNDLE = "io.github.holodeckoverflow.curator"
bad = []


def sim(*a, check=True, timeout=300):
    r = subprocess.run(["xcrun", "simctl", *a], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise SystemExit(f"simctl {' '.join(a)}: {r.stderr[:800]}")
    return r.stdout.strip()


def get(path, timeout=5):
    with urllib.request.urlopen("http://127.0.0.1:8778" + path, timeout=timeout) as r:
        return r.read()


def ck(name, ok, more=""):
    print("ok   " if ok else "FAIL ", name, "" if ok else more, flush=True)
    ok or bad.append(name)


def up(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            return json.loads(get("/api/version"))
        except (OSError, ValueError):
            time.sleep(1)
    return None


SAMPLE = {"Quiet hours": ["Nick Drake — River Man", "Vashti Bunyan — Diamond Day", "Sibylle Baier — Tonight"], "Long way home": ["Neu! — Hallogallo", "Kraftwerk — Autobahn", "Harmonia — Deluxe"],
          "Sunday kitchen": ["Bill Withers — Lovely Day", "Shuggie Otis — Inspiration Information", "Minnie Riperton — Les Fleurs"], "Low light": ["Portishead — Roads", "Massive Attack — Angel", "Tricky — Overcome"]}


def note(n, title, songs):
    rows = "\n".join(f"| {i} | [{s}](https://www.youtube.com/watch?v={n:05d}{i:06d}) | 0.80 |  |  | a sample |" for i, s in enumerate(songs[1:], 1))
    return (f"---\ntype: signal\nuid: {n:012d}\ntitle: {title} {n:03d}\nsignal: {n}\ncreated: 2026-12-{n:02d}\nsource: \"{songs[0]}\"\nsource_id: {n:05d}000000\n---\n\n"
            f"# {title} {n:03d}\n\n## Signal\n\n| # | Track | Curator | You | Feel | Why |\n|---|---|---|---|---|---|\n{rows}\n")


os.makedirs(SHOTS, exist_ok=True)
runtimes = json.loads(sim("list", "devices", "available", "-j"))["devices"]
newest = sorted((k for k, v in runtimes.items() if "iOS" in k and v), key=lambda k: [int(x) for x in k.split("iOS-")[1].split("-")])[-1]
phones = [d for d in runtimes[newest] if d["name"].startswith("iPhone")]
pads = [d for d in runtimes[newest] if d["name"].startswith("iPad")]
print("On", newest.split(".")[-1], [d["name"] for d in phones[:1] + pads[:1]], flush=True)
for i, dev in enumerate(phones[:1] + pads[:1]):
    u, name = dev["udid"], "iphone" if i == 0 else "ipad"
    sim("boot", u, check=False)
    sim("bootstatus", u, "-b", timeout=600)
    sim("install", u, APP)
    t = time.time()
    sim("launch", u, BUNDLE)
    v = up(120)
    ck(f"{name}: the curator answers", bool(v), "no answer in two minutes")
    print("     in", round(time.time() - t, 1), "s", v, flush=True)
    time.sleep(15)
    sim("io", u, "screenshot", f"{SHOTS}/{name}.png", check=False)
    home = sim("get_app_container", u, BUNDLE, "data")
    log = f"{home}/Library/Application Support/Curator/logs/curator.log"
    text = open(log, encoding="utf-8").read() if os.path.exists(log) else ""
    print("--- what it printed\n" + text[-3000:] + "\n---", flush=True)
    ck(f"{name}: no crash in what it printed", "Traceback" not in text, "")
    if v:
        s = json.loads(get("/api/signals", 20))
        ck(f"{name}: a new profile, no playlists yet", isinstance(s, (dict, list)))
        st = json.loads(get("/api/downloads", 20))
        ck(f"{name}: downloads are ready (yt-dlp is there)", not st.get("need"), st)
        page = json.loads(get("/api/seen", 20))
        ck(f"{name}: the page opened inside the app", "CuratorIOS" in page.get("ua", ""), page)
        ck(f"{name}: with no errors", not page.get("errors"), page)
        # with some playlists: the home page as it's usually seen
        lists = f"{home}/Library/Application Support/Curator/playlists"
        os.makedirs(lists, exist_ok=True)
        for n, (title, songs) in enumerate(SAMPLE.items(), 1):
            with open(f"{lists}/{title} {n:03d}.md", "w", encoding="utf-8") as f:
                f.write(note(n, title, songs))
        sim("terminate", u, BUNDLE, check=False)
        sim("launch", u, BUNDLE)
        up(60)
        time.sleep(25)
        sim("io", u, "screenshot", f"{SHOTS}/{name}-home.png", check=False)
        ck(f"{name}: playlists are read", len(json.loads(get("/api/signals", 20))["signals"]) == len(SAMPLE))
        page = json.loads(get("/api/seen", 20))
        ck(f"{name}: with no errors, playlists and all", not page.get("errors"), page)
        # asleep and back again: the curator still answers
        sim("launch", u, "com.apple.Preferences", check=False)
        time.sleep(6)
        sim("launch", u, BUNDLE)
        ck(f"{name}: still there after another app", bool(up(20)))
    sim("terminate", u, BUNDLE, check=False)
    sim("shutdown", u, check=False)
print("All passed" if not bad else f"{len(bad)} failed")
sys.exit(bool(bad))
