"""python3 tests/test_mix.py  (no internet needed: a signal from several songs, none of them leading)"""
import collections, json, os, sys, tempfile
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-mix-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
SEEDS = {"Cash": 1955, "Portishead": 1994, "Kraftwerk": 1970, "Gaye": 1961}
NAMES = list(SEEDS) + [f"{s} friend {i}" for s in SEEDS for i in range(12)] + [f"{s} far {i}" for s in SEEDS for i in range(8)]
ID = {n: i + 1 for i, n in enumerate(NAMES)}
class DZ:
    calls = 0
    def __init__(self, *a, **k): pass
    def data(self, path, **q):
        if path == "/search":
            n = next((s for s in SEEDS if s.lower() in q["q"].lower()), None)
            return [{"artist": {"id": ID[n], "name": n}, "title": "Song", "id": ID[n], "rank": 1}] if n else []
        if path == "/genre": return []
        if path == "/search/artist": return []
        aid = int(path.split("/")[2]); n = NAMES[aid - 1]; root = n.split(" ")[0]
        if path.endswith("related"):
            kind = "friend" if n in SEEDS else "far"
            return [{"id": ID[x], "name": x} for x in NAMES if x.startswith(f"{root} {kind}")]
        if path.endswith("albums"): return [{"release_date": f"{SEEDS[root]}-01-01", "record_type": "album", "title": "T", "genre_id": 1}] * 2
        return [{"title": f"{w} by {n}", "artist": {"id": aid, "name": n}, "album": {"title": "T"}, "rank": 5, "id": aid * 10 + i} for i, w in enumerate(("One", "Two", "Three"))]
class MB:
    failed, used = [], {}
    def __init__(self, *a, **k): pass
    def artist(self, n, mbid=None): return {"tags": {f"{n.split(' ')[0].lower()} sound": 1.0, "nocturnal": .5}, "era": None}
    def song(self, a, t): return self.artist(a)
    def lineage(self, n): raise AssertionError("a mix follows no one song's lineage")
    def summary(self): return ""
S.curator_engine.Deezer = DZ; S.curator_sources.Ensemble = MB; S.researcher = lambda: None; S.sound_hook = lambda *a, **k: None
S.curator_threads.MusicBrainz = lambda *a, **k: None
looked = []; S.resolve_track = lambda q, **k: (looked.append(q) or "AAAAAAAAAAA", q)
S.activate()
S_seen, real_apply = [], S.curator_threads.apply
def counted(hood, *a, **k): S_seen.append(len({c["artist"] for c in hood["cands"]})); return real_apply(hood, *a, **k)
S.curator_threads.apply = counted
def make(**d):
    S.gen.update(token="t", running=True, cancelled=False, error="", file="", mixed=bool(d.get("mix")))
    S._generate(d, "t")
    if S.gen["error"]: raise AssertionError(S.gen["error"])
    return S.parse(S.SIGNALS / S.gen["file"])
four = [{"label": f"{s} — Song"} for s in SEEDS]
s = make(query="Cash — Song", seeds=four, mix='A low voice, "past midnight"', name="Past midnight, one guitar", feeling=["nocturnal"], feeling_text="x")
ck("named and sourced by the answers, not the first song", s["title"].startswith("Past midnight, one guitar") and s["source"] == "A low voice, 'past midnight'" and s["sourceId"] == "", (s["title"], s["source"], s["sourceId"]))
ck("it remembers the mix", s["mix"] == [x["label"] for x in four], s["mix"])
ck("nothing is looked up to play first", not looked, looked)
n = collections.Counter(t["artist"].split(" ")[0] for t in s["tracks"]); ck("every answer gets a fair share", len(s["tracks"]) == 12 and len(n) == 4 and min(n.values()) >= 2 and max(n.values()) <= 4, n)
early = {t["artist"].split(" ")[0] for t in s["tracks"][:5]}; ck("from the start, not only at the end", len(early) >= 3, [t["artist"] for t in s["tracks"]])
wrong = [(t["artist"], t["why"]) for t in s["tracks"] if any(o in t["why"] for o in SEEDS if o != t["artist"].split(" ")[0])]; ck("the reasons name the right song", not wrong, wrong)
ck("a mix of four looks up about as much as one song does", S_seen and max(S_seen) <= 60, S_seen)
text = (S.SIGNALS / s["file"]).read_text(encoding="utf-8"); ck("the note says so", "a mix: A low voice" in text and "no song leads: Cash — Song; Portishead — Song" in text and text.count("**Source:**") == 1, text[:900])
s2 = make(query="Cash — Song", seeds=four[:1], mix="A low voice", name="Low and close"); ck("one answer is still a mood, not that song", s2["source"] == "A low voice" and not s2["sourceId"], s2["source"])
s3 = make(query="Nobody — X", seeds=[{"label": "Nobody — X"}] + four[1:3], mix="Two of three"); ck("one it can't find doesn't stop the rest", len(s3["tracks"]) >= 6)
MB.lineage = lambda self, n: []
s4 = make(query="Kraftwerk — Song"); ck("a signal from one song is as before", s4["sourceId"] == "AAAAAAAAAAA" and s4["mix"] == [] and s4["title"].startswith("Song") and "a mix" not in (S.SIGNALS / s4["file"]).read_text(encoding="utf-8"), s4["source"])
S.delete_signal({"file": s["file"]}); d = S.deleted_list()["deleted"][0]; ck("deleted: 12 songs, and its mix", d["songs"] == 12 and len(d["mix"]) == 4, d)
S.restore_signal({"file": d["file"]}); back = next(x for x in S.all_signals() if x["title"].startswith("Past")); ck("and back", len(back["mix"]) == 4)
S.album_art = lambda *a: ""; S.share_page({"file": back["file"], "preview": True}); S.export_m3u({"what": "playlist", "file": back["file"]}); S.load_signals(); ck("sharing, exporting and listing work", True)
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
