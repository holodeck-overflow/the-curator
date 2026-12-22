"""python3 tests/test_pace.py  (no internet needed: a slow PC, slow sites, and still a signal in good time)"""
import os, sys, tempfile, time
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-pace-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sound, threads as T
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
clock = [1000.0]; sound.time = T.time = type("t", (), {"time": staticmethod(lambda: clock[0]), "sleep": staticmethod(lambda s: None)})
class Ears(sound.Ears):
    def __init__(self, each=4): self.heard = []; self.each = each
    def text(self, w): return None
    def save(self, force=False): pass
    def analyse_preview(self, key, url): self.heard.append(key); clock[0] += self.each; return {"vec": [len(self.heard) % 5, 1], "feat": {}}
cands = [{"preview": "u", "dzid": i, "ring": i % 3} for i in range(60)]
for i in (50, 7, 33): cands[i]["likely"] = (50, 7, 33).index(i)
e = Ears(); t = clock[0]; n = e.score(cands, {"vec": [1, 1]})
ck("listening stops once there's enough to go by", 10 <= n <= 13 and clock[0] - t <= 50, (n, clock[0] - t)); ck("the likeliest first", e.heard[:3] == ["50", "7", "33"], e.heard[:4])
e = Ears(12); t = clock[0]; n = e.score([dict(c) for c in cands], {"vec": [1, 1]})
ck("a slow PC (12 seconds a song) still stops in good time, with enough to compare", n >= 6 and clock[0] - t <= 75, (n, clock[0] - t))
class KB:
    def get(self, k, fresh=True): return {"tags": {"known": 1.0}} if k.endswith("a40") else None
class MB:
    kb = KB(); asked = []
    def artist(self, n): self.asked.append(n); clock[0] += 2; return {"tags": {"x": 1.0}}
    def song(self, a, t): return {"tags": {"x": 1.0}, "era": None}
hood = {"A": {"name": "S"}, "seed": {"title": "t"}, "era0": 1990, "genre0": 1, "cands": [{"artist": f"A{i}", "ring": 2 if i < 30 else 1, "pos": i % 30, "close": .1, "facts": {"era": 1990, "genre": 1}} for i in range(60)]}
t = clock[0]; T.apply(hood, [], MB()); took = clock[0] - t
ck("looking artists up stops in time", took <= 64, took); ck("the nearest were looked up, what's known already is used, the rest is for later", all(int(a[1:]) >= 30 for a in MB.asked[1:25]) and next(c for c in hood["cands"] if c["artist"] == "A40")["tags"] and len(hood["unread"]) >= 20, (MB.asked[:30], len(hood["unread"])))
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
