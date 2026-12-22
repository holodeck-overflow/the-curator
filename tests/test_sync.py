"""python3 tests/test_sync.py  (two Curators on this computer: the linked profile, and every other one)"""
import json, os, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
TMP = Path(tempfile.mkdtemp(prefix="curator-sync-"))
sync.Sync._announce_loop = sync.Sync._listen_loop = sync.Sync._auto_loop = lambda self: None
class Device:
    def __init__(self, name, port):
        self.root = TMP / name; self.p = {}; self.add("main", "You")
        lib = self.root / "lib"; lib.mkdir()
        h = {"profile_paths": lambda k: (str(self.dir(k)), str(self.root / k / "listen.jsonl")) if k in self.p else None, "active": lambda: "main",
             "profile_name": lambda k: self.p[k]["name"] if k in self.p else "", "listen_lock": threading.Lock(), "local_files": dict, "local_path": lambda u: None,
             "library": lambda: lib, "import_code": None, "import_profile": None, "changed": lambda: None,
             "profiles": lambda: [{"pid": k, **v} for k, v in self.p.items()], "make_profile": lambda n, u: self.add(n.lower(), n, u), "profile_uid": lambda k, u: self.p[k].update(uid=u)}
        self.s = sync.Sync(self.root, False, h, port=port); self.s.cfg["name"] = name; self.s.set_enabled(True); self.at = f"127.0.0.1:{port}"
    def dir(self, k): return self.root / k / "sig"
    def add(self, k, name, uid=""):
        while k in self.p: k += "x"
        self.p[k] = {"name": name, "uid": uid or os.urandom(16).hex()}; self.dir(k).mkdir(parents=True); return k
    def note(self, k, title, vid, feel=""):
        (self.dir(k) / f"{title}.md").write_text(f"---\ntype: signal\nuid: {vid}\ntitle: {title}\ncreated: 2026-12-20\n---\n\n# {title}\n\n| # | Track | Curator | You | Feel | Why |\n|---|---|---|---|---|---|\n| 1 | [X — One](https://www.youtube.com/watch?v={vid}) | 0.90 |  | {feel} | a |\n", encoding="utf-8")
    def has(self, name): k = next((k for k, v in self.p.items() if v["name"] == name), None); return sorted(p.stem for p in self.dir(k).glob("*.md")) if k else None
    def text(self, name, title): k = next(k for k, v in self.p.items() if v["name"] == name); return (self.dir(k) / f"{title}.md").read_text(encoding="utf-8")
def pair(a, b): b.s.open_pairing(); a.s.pair_with(b.at, b.s.pin["code"])
pc, phone = Device("PC", 18811), Device("Phone", 18812)
pc.add("test", "Test"); pc.note("main", "Mine 001", "aaaaaaaaaaa"); pc.note("test", "Rain 001", "bbbbbbbbbbb")
(pc.root / "test" / "listen.jsonl").write_text(json.dumps({"ts": "2026-12-20T10:00:00", "event": "play", "id": "bbbbbbbbbbb", "file": "Rain 001.md"}) + "\n")
pair(phone, pc); 
def go(a, b):
    for _ in range(100):                      # pairing starts one by itself
        r = a.s.sync_with(b.s.cfg["id"])
        if not r.get("busy"): return r
        time.sleep(.1)
    return r
r = go(phone, pc); ck("the linked profile syncs, the other stays private", r.get("ok") and phone.has("You") == ["Mine 001"] and phone.has("Test") is None, (r, phone.p))
pc.s.cfg["all"] = True; r = go(phone, pc); ck("switched on at the PC: the phone gets Test, whoever starts the sync", r.get("ok") and phone.has("Test") == ["Rain 001"] and "Test: playlists 1 in" in r["result"], (r, phone.p))
ck("kept apart from the linked one", phone.has("You") == ["Mine 001"] and pc.has("You") == ["Mine 001"])
ck("with what was played in it", "bbbbbbbbbbb" in (phone.root / "test" / "listen.jsonl").read_text() and not (phone.root / "main" / "listen.jsonl").exists())
phone.note("test", "Rain 001", "bbbbbbbbbbb", "love"); time.sleep(.02); phone.note("test", "New 002", "ccccccccccc"); r = go(pc, phone)
ck("changes come back the other way", "love" in pc.text("Test", "Rain 001") and pc.has("Test") == ["New 002", "Rain 001"], (r, pc.has("Test")))
r = go(pc, phone); ck("nothing left to do, no second copy", r["result"].count("already the same") == 2 and len(pc.p) == len(phone.p) == 2, (r, phone.p)); ck("shown by name", pc.s.status()["peers"][0]["more"] == ["Test"])
go(phone, pc); (phone.dir("test") / "New 002.md").unlink(); go(phone, pc); ck("a playlist taken away goes to Deleted there", pc.has("Test") == ["Rain 001"] and (pc.dir("test") / "Deleted" / "New 002.md").is_file())
pc.s.cfg["all"] = False; pc.note("test", "Rain 001", "bbbbbbbbbbb", "up"); go(phone, pc); ck("already shared: it goes on syncing", "up" in phone.text("Test", "Rain 001"))
tab = Device("Tablet", 18813); tab.add("test", "Test"); tab.note("test", "Tablet's own 001", "ddddddddddd"); pc.s.cfg["all"] = True; pair(tab, pc); r = go(tab, pc)
ck("a private profile of the same name isn't mixed in", tab.has("Test") == ["Tablet's own 001"] and tab.has("Test (PC)") == ["Rain 001"] and "Tablet's own 001" not in pc.has("Test"), (r, tab.p))
tv = Device("TV", 18814); tv.add("test", "Test"); tv.note("test", "TV's 001", "eeeeeeeeeee"); tv.s.cfg["all"] = True; pair(tv, pc); r = go(tv, pc)
ck("shared from both sides under one name: they become one", tv.has("Test") == ["Rain 001", "TV's 001"] == pc.has("Test") and len(tv.p) == 2 and len(pc.p) == 2, (r, tv.p, pc.p, pc.has("Test")))
r = go(phone, pc); ck("and it reaches the first device under the id it knows", r.get("ok") and phone.has("Test") == ["Rain 001", "TV's 001"] and len(phone.p) == 2, (r, phone.p))
try: phone.s._call(pc.s.cfg["id"], "/sync/manifest?pf=" + "ab" * 16); ck("a profile that isn't shared can't be asked for", False)
except ValueError as e: ck("a profile that isn't shared can't be asked for", "isn't shared" in str(e), e)
del phone.s.h["profiles"]; r = go(pc, phone); ck("an older Curator there: the linked one still syncs, and it says what to do", r.get("ok") and "update The Curator on Phone" in r["result"], r)
import server as S
S.PROFILES = TMP / "profiles.json"; S.DATA = TMP / "data"; S.DATA.mkdir(); a = S.every_profile(); ck("ids are given once and kept", len(a[0]["uid"]) == 32 and S.every_profile() == a); was = S.profiles_data()["active"]; k = S.make_profile("Mum & Dad", "ab" * 16); ck("a new profile without switching to it", S.profiles_data()["active"] == was and k == "mum-dad" and S.every_profile()[-1]["uid"] == "ab" * 16)
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
