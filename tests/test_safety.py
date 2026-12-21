"""Data safety: run with  python3 tests/test_safety.py  (starts its own copies on spare ports, in temporary folders)."""
import json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error, socket
from pathlib import Path
APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import store, sync
ROOT = Path(tempfile.mkdtemp(prefix="curator-test-"))
FAILED, APPS = [], []


def check(name, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + name + (f"  [{more}]" if more and not ok else ""))
    if not ok:
        FAILED.append(name)


def note(title, n, created, uid, ids, plays=0):
    rows = "\n".join(f"| {i} | [Artist {v} — Song {v}](https://www.youtube.com/watch?v={v}) | 0.50 |  |  | why {i} |" for i, v in enumerate(ids, 1))
    return (f"---\ntype: signal\nuid: {uid}\ntitle: {title} {n:03d}\nsignal: {n}\ncreated: {created}\nsource: \"Seed — {title}\"\n"
            f"source_id: {ids[0][:-1]}Z\nplays: {plays}\ntags:\n  - music\n---\n\n# {title} {n:03d}\n\nSignal {n:03d}, generated.\n\n"
            f"**Your notes on the source:**\n\n## Signal\n\n| # | Track | Curator | You | Feel | Why |\n|---|---|---|---|---|---|\n{rows}\n\n## Your notes\n")


vid = lambda a, b: f"{a:02d}{b:02d}aaaaaaa"


class App:
    def __init__(self, name, port, n=6):
        self.dir, self.port, self.sp = ROOT / name, port, port + 100
        self.sig = self.dir / "playlists"
        self.sig.mkdir(parents=True)
        for k in range(1, n + 1):
            (self.sig / f"List{k} {k:03d}.md").write_text(note(f"List{k}", k, f"2026-12-{k:02d}T10:00:00", f"uid{k}", [vid(k, j) for j in range(1, 6)]))
        self.log = open(self.dir / "log", "a")
        APPS.append(self)

    def start(self, env=None):
        e = dict(os.environ, HOME=str(self.dir), CURATOR_DATA=str(self.dir), CURATOR_APP="1", CURATOR_PORT=str(self.port), CURATOR_SYNC_PORT=str(self.sp), **(env or {}))
        self.p = subprocess.Popen([sys.executable, str(APP / "server.py")], env=e, stdout=self.log, stderr=self.log, cwd=str(self.dir))
        for _ in range(80):
            time.sleep(.2)
            try:
                self.get("/api/version"); return self
            except Exception:
                pass
        raise SystemExit("didn't start: " + (self.dir / "log").read_text()[-800:])

    def kill(self):
        self.p.send_signal(signal.SIGKILL); self.p.wait()

    def get(self, path, **h):
        return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=h), timeout=20))

    def post(self, path, d, **h):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(d).encode(), {"Content-Type": "application/json", **h})
        try:
            return json.load(urllib.request.urlopen(r, timeout=40))
        except urllib.error.HTTPError as e:
            return dict(json.loads(e.read() or b"{}"), code=e.code)

    def s(self, name):
        return next(x for x in self.get("/api/signals") if x["title"].startswith(name + " "))

    def text(self, name):
        return store.read(self.sig / self.s(name)["file"])


def pair(a, b):
    a.post("/api/sync", {"action": "on"}); b.post("/api/sync", {"action": "on"})
    for x in (a, b):
        c = json.loads((x.dir / "sync/sync.json").read_text())
    a.post("/api/sync", {"action": "pairing"})
    pin = a.get("/api/sync")["pin"]; aid = a.get("/api/sync")["id"]
    for _ in range(60):
        near = [n["id"] for n in b.get("/api/sync")["nearby"]]
        if aid in near:
            break
        b.post("/api/sync", {"action": "address", "address": f"127.0.0.1:{a.sp}"}); time.sleep(.5)
    r = b.post("/api/sync", {"action": "pair", "id": aid, "code": pin})
    assert not r.get("error"), r


def go(a, b, n=1):
    for _ in range(n):
        for _ in range(40):
            if not a.get("/api/sync")["busy"] and not b.get("/api/sync")["busy"]:
                break
            time.sleep(.5)
        last = [p.get("last") for p in a.get("/api/sync")["peers"]]
        a.post("/api/sync", {"action": "sync", "id": a.get("/api/sync")["peers"][0]["id"]}); time.sleep(.3)
        for _ in range(60):
            if not a.get("/api/sync")["busy"]:
                break
            time.sleep(.3)
        time.sleep(1.1)
    return a.get("/api/sync")["peers"][0]["result"]


names = lambda a: sorted(p.name for p in store.notes(a.sig) if "Taste" not in p.name)
flat = lambda a: {p.relative_to(a.sig).as_posix(): store.read(p) for p in a.sig.rglob("*.md") if p.is_file() and "Taste" not in p.name}


def main():
    A = App("A", 9311).start()
    # --- renumbering
    A.post("/api/delete", {"file": A.s("List2")["file"]})
    check("delete closes the gap", names(A) == ["List1 001.md", "List3 002.md", "List4 003.md", "List5 004.md", "List6 005.md"], names(A))
    A.kill()
    for p in list(A.sig.glob("List[3-6]*.md")):                 # as an older version left them when it was stopped
        p.rename(p.with_name(p.name + ".renumber-9"))
    A.start()
    check("hidden notes are brought back", len(A.get("/api/signals")) == 5, len(A.get("/api/signals")))
    bad = 0
    for k in range(12):                                         # killed at a random moment while renumbering
        f = A.s("List1")["file"]
        t = threading.Thread(target=lambda: A.post("/api/rename", {"file": f, "title": "List1"}) if False else None); t.start()
        (A.sig / f"New{k} 000.md").write_text(note(f"New{k}", 0, f"2026-11-{k + 1:02d}T10:00:00", f"new{k}", [vid(50 + k, j) for j in range(1, 6)]))
        want = 5 + k + 1
        q = threading.Thread(target=lambda: _quiet(A, "/api/renumber")); q.start(); time.sleep(.004 * k); A.kill(); q.join()
        A.start()
        got = A.get("/api/signals")
        if len(got) != want or [s["signal"] for s in got] != list(range(1, want + 1)):
            bad += 1
    check("killed while renumbering: nothing missing, numbers right (12 tries)", bad == 0, bad)
    # --- listening log
    f = A.s("List3")["file"]
    for _ in range(3):
        A.post("/api/listen", {"event": "play", "file": f, "id": vid(3, 1), "label": "x"})
    with open(A.dir / "listening.jsonl", "a") as g:
        g.write('{"ts": "2026-12-21T10:00:00", "event": "pl')
    check("torn log line: plays still counted", A.s("List3")["stats"].get("plays") == 3, A.s("List3")["stats"])
    A.post("/api/listen", {"event": "play", "file": f, "id": vid(3, 1), "label": "x"})
    check("and the next play is kept", A.s("List3")["stats"].get("plays") == 4 and "plays: 4" in A.text("List3"))
    # --- two windows
    s = A.s("List4"); was = {"sourceNotes": "", "tracks": [{"id": t["id"], "feel": "", "you": None, "removed": False} for t in s["tracks"]]}
    tr = lambda i, feel: [dict(t, feel=feel if k == i else "") for k, t in enumerate(was["tracks"])]
    A.post("/api/save", {"file": s["file"], "was": was, "sourceNotes": "", "tracks": tr(0, "love")})
    A.post("/api/save", {"file": s["file"], "was": was, "sourceNotes": "", "tracks": tr(3, "up")})
    feels = [t["feel"] for t in A.s("List4")["tracks"]]
    check("two windows keep each other's marks", feels == ["love", "", "", "up", ""], feels)
    p = A.sig / s["file"]
    store.write(p, store.read(p).replace("| 5 |", f"| 6 | [New — Row](https://www.youtube.com/watch?v={vid(4, 9)}) |  |  |  | by hand |\n| 7 | [Band — Page](https://example.com/x) |  |  |  | web |\n| 5 |"))
    A.post("/api/save", {"file": s["file"], "was": was, "sourceNotes": "", "tracks": tr(1, "love")})
    t = store.read(p)
    check("rows added outside the page stay", vid(4, 9) in t and "example.com/x" in t)
    order = [was["tracks"][k] for k in (4, 0, 1, 2, 3)]
    A.post("/api/save", {"file": s["file"], "was": was, "sourceNotes": "", "tracks": order})
    check("reordering still works", A.s("List4")["tracks"][0]["id"] == vid(4, 5), [t["id"] for t in A.s("List4")["tracks"]])
    # --- many changes at once
    s5 = A.s("List5"); err = []
    def heart(i):
        r = A.post("/api/feel", {"file": s5["file"], "id": s5["tracks"][i % 5]["id"], "feel": "love"}); err.append(r.get("error"))
    def play(i):
        A.post("/api/listen", {"event": "play", "file": s5["file"], "id": s5["tracks"][0]["id"], "label": "x"})
    ts = [threading.Thread(target=f, args=(i,)) for i in range(30) for f in (heart, play)]
    [t.start() for t in ts]; [t.join() for t in ts]
    x = A.s("List5")
    check("30 hearts and 30 plays at once: all kept", all(t["feel"] == "love" for t in x["tracks"]) and x["stats"]["plays"] == 30 and "plays: 30" in A.text("List5") and not any(err), [x["stats"], err[:3]])
    # --- odd files
    (A.sig / "Old 777.md").write_bytes(note("Café", 777, "2026-10-01T10:00:00", "cafe", [vid(77, j) for j in range(1, 6)]).encode("cp1252"))
    (A.sig / "folder.md").mkdir()
    check("a note in another encoding, and a folder called .md", any("Café" in s["title"] for s in A.get("/api/signals")))
    r = A.post("/api/rename", {"file": A.s("List6")["file"], "title": r"AC\DC \1"})
    check("a backslash in a name", not r.get("error") and A.s(r"AC\DC \1"), r)
    A.kill(); A.start(); check("still starts", len(A.get("/api/signals")) > 5)
    spread = note("Wide", 90, "2026-10-02T10:00:00", "wide", [vid(60, j) for j in range(1, 6)]).replace("\n", "\n\n")
    (A.sig / "Wide 090.md").write_text(spread); A.post("/api/renumber", {})
    check("doubled blank lines are closed up", A.text("Wide").count("\n") < 40 and len(A.s("Wide")["tracks"]) == 5, A.text("Wide").count("\n"))
    p = A.sig / A.s("List4")["file"]; store.write(p, store.read(p) + "\n[[List3 ###]] and [[List3 077|that one]]\n"); A.post("/api/renumber", {})
    n = A.s("List3")["file"][:-3]
    check("links to old numbers are repaired", f"[[{n}]] and [[{n}|that one]]" in A.text("List4"), A.text("List4")[-80:])
    # --- damaged settings
    A.post("/api/profiles", {"action": "new", "name": "Friend"}); A.post("/api/profiles", {"action": "switch", "id": "main"}); A.kill()
    (A.dir / "profiles.json").write_text('{"active": "ma'); A.start()
    check("a damaged profiles file comes back from its copy", len(A.get("/api/profiles")["profiles"]) == 2)
    A.post("/api/profiles", {"action": "switch", "id": "main"})
    # --- other websites
    d = {"file": A.s("List1")["file"]}
    check("a post from another site is refused", A.post("/api/delete", d, Origin="https://evil.example").get("code") == 403)
    check("so is one sent to another host name", A.post("/api/delete", d, Host="evil.example").get("code") == 403)
    for path in ("/settings.json", "/sync/sync.json", "/listening.jsonl", "/server.py", "/"):
        try:
            c = urllib.request.urlopen(f"http://127.0.0.1:{A.port}{path}", timeout=5); c = (c.status, c.geturl())
        except urllib.error.HTTPError as e:
            c = e.code
        check(f"GET {path}", c == 404 if path != "/" else c[0] == 200, c)
    # --- backup and restore
    A.post("/api/backup", {"action": "now"}); name = A.get("/api/backups")["backups"][0]["name"]; before = flat(A)
    f = A.s("List3")["file"]; A.post("/api/comment", {"file": f, "label": "x", "text": "later"}); (A.sig / A.s("List4")["file"]).unlink()
    A.post("/api/delete", {"file": A.s("List1")["file"]}); A.post("/api/renumber", {})
    r = A.post("/api/backup", {"action": "restore", "name": name})
    after = flat(A)
    check("restore brings everything back", not r.get("error") and {k: v for k, v in after.items() if not k.startswith("Deleted")} == {k: v for k, v in before.items() if not k.startswith("Deleted")}, [r.get("error"), sorted(set(before) ^ set(after))])
    A.kill()

    # --- songs that won't play
    # --- sync
    B, C = App("B", 9321).start(), App("C", 9331, 0).start()
    pair(B, C); go(B, C)
    check("first sync to an empty device", names(B) == names(C) and len(names(C)) == 6, names(C))
    B.post("/api/comment", {"file": B.s("List1")["file"], "label": "Song", "text": "from B"}); B.post("/api/feel", {"file": B.s("List1")["file"], "id": B.s("List1")["sourceId"], "feel": "love"})
    C.post("/api/listen", {"event": "play", "file": C.s("List1")["file"], "id": vid(1, 1), "label": "x"}); C.post("/api/comment", {"file": C.s("List1")["file"], "label": "Song", "text": "from C"})
    B.post("/api/feel", {"file": B.s("List2")["file"], "id": vid(2, 1), "feel": "love"}); C.post("/api/feel", {"file": C.s("List2")["file"], "id": vid(2, 3), "feel": "up"})
    go(B, C, 2)
    ok = all("from B" in x.text("List1") and "from C" in x.text("List1") and "plays: 1" in x.text("List1") and x.s("List1")["sourceFeel"] == "love" and
             [t["feel"] for t in x.s("List2")["tracks"]] == ["love", "", "up", "", ""] for x in (B, C))
    check("comments, play counts and hearts from both sides", ok, B.text("List1")[-300:])
    B.post("/api/rename", {"file": B.s("List3")["file"], "title": "Renamed"}); C.post("/api/feel", {"file": C.s("List3")["file"], "id": vid(3, 2), "feel": "love"})
    go(B, C, 2)
    check("a rename syncs, and a heart on the other side survives it", names(B) == names(C) and "Renamed 003.md" in names(C) and B.s("Renamed")["tracks"][1]["feel"] == "love", [names(B), names(C)])
    B.post("/api/delete", {"file": B.s("List4")["file"]}); go(B, C, 2)
    check("a delete syncs", names(B) == names(C) and len(names(C)) == 5, names(C))
    same = flat(B) == flat(C); go(B, C, 3)
    check("identical, and stays so", same and flat(B) == flat(C), [k for k in flat(B) if flat(B).get(k) != flat(C).get(k)])
    size = sum(len(t) for t in flat(B).values()); go(C, B, 3); check("nothing grows", size == sum(len(t) for t in flat(B).values()))
    n = len(store.read_rows(B.dir / "listening.jsonl"))
    with open(B.dir / "listening.jsonl", "a") as g:
        g.write('{"ts": "2026-12-2')
    go(B, C); check("torn line, then a sync: history kept", len(store.read_rows(B.dir / "listening.jsonl")) == n == len(store.read_rows(C.dir / "listening.jsonl")))
    gone = store.notes(B.sig)
    for p in gone:
        if "List" in p.name or "Renamed" in p.name:
            p.unlink()
    r = go(B, C, 1); go(B, C)
    check("playlists lost on one device come back from the other", len(names(B)) == 5 == len(names(C)), [r, names(B), names(C)])
    # edits while a sync is running
    lost = 0
    for k in range(8):
        f = B.s("List5"); i = k % 5; feel = ("love", "up")[k % 2]
        C.post("/api/comment", {"file": C.s("List5")["file"], "label": "Song", "text": f"c{k}"})
        threading.Thread(target=lambda: _sync(B)).start(); time.sleep(.03 * k)
        B.post("/api/comment", {"file": f["file"], "label": "Song", "text": f"b{k}"}); time.sleep(1.5)
    go(B, C, 2)
    for x in (B, C):
        lost += sum(f" {c}{k}\n" not in x.text("List5") + "\n" for k in range(8) for c in "bc")
    check("comments written during a sync are kept (16, both devices)", lost == 0, lost)
    C.kill(); threading.Thread(target=lambda: _sync(B)).start(); time.sleep(3); C.start(); go(B, C)
    check("a sync cut off half-way recovers", flat(B) == flat(C))
    B.kill(); C.kill()


def _sync(a):
    try:
        a.post("/api/sync", {"action": "sync", "id": a.get("/api/sync")["peers"][0]["id"]})
    except Exception:
        pass


def _quiet(a, path):
    try:
        a.post(path, {})
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    finally:
        for a in APPS:
            if getattr(a, "p", None) and a.p.poll() is None:
                a.p.kill()
    print("\n" + (f"{len(FAILED)} FAILED: {FAILED}" if FAILED else "All passed")); print(ROOT)
