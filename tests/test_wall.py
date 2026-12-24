"""python3 tests/test_wall.py  (no internet needed: browsing the wall, and what a like there is worth)"""
import json, os, sys, tempfile
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-wall-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S, store
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
S.activate()
def note(n, rows, source="Low — Words", sid="SSSSSSSSSSS"):
    body = "\n".join(f"| {i} | [{l}](https://www.youtube.com/watch?v={v}) | 0.50 | {you} | {feel} | w |" for i, (l, v, you, feel) in enumerate(rows, 1))
    store.write(S.SIGNALS / f"List {n:03d}.md", f"---\ntype: signal\nuid: {n:012d}\ntitle: List {n:03d}\nsignal: {n}\ncreated: 2026-12-01\nsource: \"{source}\"\nsource_id: {sid}\n---\n\n# List\n\n## Signal\n\n{S.TABLE_HEAD[0]}\n{S.TABLE_HEAD[1]}\n{body}\n")
note(1, [("Spain — I Lied", "AAAAAAAAAA1", "", "love"), ("Codeine — D", "AAAAAAAAAA2", "", ""), ("Bark — Woof", "AAAAAAAAAA3", "", "down"), ("Gone — Away", "AAAAAAAAAA4", "removed", "")])
like = lambda l, on=True, **k: S.wall_like({"label": l, "on": on, **k})
state = lambda: {l: (w, st) for l, w, st in S.wall_weights(S.all_signals())}
taste = lambda: S.engine_taste(S.all_signals())[0]["liked_artists"]
proof = lambda l: sum(e["weight"] for e in S.thread_evidence(S.all_signals()) if e["label"] == l)
r = like("Slowdive — Alison", art="https://cdn-images.dzcdn.net/images/cover/ab/500x500-000000-80-0-0.jpg")
ck("a like on the wall is a nudge: half a thumbs up", state()["Slowdive — Alison"] == (1, "maybe") and proof("Slowdive — Alison") == 1 and r["likes"][0]["state"] == "maybe", (state(), r))
ck("which already leans the taste", "Slowdive" in taste(), taste())
ck("the cover you saw is kept", S.album_art("Slowdive", "Alison").endswith("/ab/1000x1000-000000-80-0-0.jpg"))
like("Slowdive — Alison"); ck("liked twice is once", len(S.wall_liked()) == 1)
row = lambda e: {"ts": "2026-12-22T21:00:00", "event": e, "file": "x", "id": "ZZZZZZZZZZZ", "label": "Slowdive — Alison"}
store.append_rows(S.LISTENS, [row("play")]); ck("half heard: still a nudge", state()["Slowdive — Alison"] == (1, "maybe"))
store.append_rows(S.LISTENS, [row("complete")]); ck("heard to the end: a thumbs up", state()["Slowdive — Alison"] == (2, "sure") and proof("Slowdive — Alison") == 2, state())
like("Codeine — D"); ck("in a playlist: a thumbs up", state()["Codeine — D"] == (2, "sure"))
before = proof("Spain — I Lied"); like("Spain — I Lied"); ck("already hearted: not counted twice", state()["Spain — I Lied"] == (0, "sure") and proof("Spain — I Lied") == before)
like("Bark — Woof"); like("Gone — Away"); ck("turned down or taken out in a playlist: that wins", state()["Bark — Woof"] == (0, "no") and state()["Gone — Away"] == (0, "no") and "Bark" not in taste(), state())
like("Slowdive — Alison", False); ck("taken back", "Slowdive — Alison" not in state() and "Slowdive" not in taste())
text = store.read(S.SIGNALS / S.WALL_NOTE); ck("a note you can read, that isn't a playlist", "- Codeine — D" in text and len(S.all_signals()) == 1 and S.profiles_list()["profiles"][0]["notes"] == 1, S.profiles_list())
like("Low — Sunflower"); like("Grouper — Clearing"); r = S.wall_keep(); new = next(s for s in S.all_signals() if s["title"].startswith("From Discover"))
ck("saved as a playlist: only those not in one, waiting to be found", [t["label"] for t in new["tracks"]] == ["Grouper — Clearing", "Low — Sunflower"] and all(t["pending"] for t in new["tracks"]) and len(new["mix"]) == 2 and r["songs"] == 2, new)
ck("and now they count in full", state()["Low — Sunflower"] == (2, "sure"))
try: S.wall_keep(); ck("nothing left to save", False)
except ValueError as e: ck("nothing left to save", "already" in str(e))
for l in ("x", "a\nb"):
    try: like(l); ck("nonsense is refused", False)
    except ValueError: ck("nonsense is refused", True)
# browsing
asked = []
class W:
    def build(self, **k): asked.append(k); return [{"artist": "New", "title": "Song", "art": "", "why": ""}]
S._wall[:] = [W()]
v = S.wall_view({"browse": True, "fresh": True}); k = asked[-1]
ck("no filters: it looks around songs you love", v["yours"] and set(v["yours"]) <= {e["label"] for e in S.thread_evidence(S.all_signals()) if e["weight"] > 0} and v["around"] == v["yours"], v)
ck("new to me: none of your artists", {"Spain", "Codeine", "Low", "Grouper"} <= set(k["skip"]), k["skip"]); ck("and never a song you have", S.song_key("Codeine — D") in k["known"] and k["vary"])
S.wall_view({"browse": True, "fresh": False, "answers": ["Beach House — Space Song"], "tags": ["dreamy"], "years": [1990, 1999]}); k = asked[-1]
ck("filters reach the engine's map", k["answers"][0] == "Beach House — Space Song" and k["tags"] == ["dreamy"] and k["years"] == (1990, 1999) and "Codeine" not in k["skip"], k)
S.wall_view({"browse": True, "loved": ["New — Song"], "n": 3}); ck("a tap leads", asked[-1]["loved"] == ["New — Song"] and asked[-1]["answers"] == [], asked[-1])
# a star on Constellations: only around that one, each found song told as it comes
class N(W):
    def build(self, found=None, **k): r = super().build(**k); found and [found(dict(t, album="A")) for t in r]; return r
S._wall[:] = [N()]
v = S.wall_view({"browse": True, "near": True, "fresh": True, "answers": ["Holy Motors — Honeymooning"], "seen": ["Shown Before"], "n": 7, "turn": "s1"}); k = asked[-1]
ck("near a star: around it alone, new to you, nothing shown before", k["answers"] == ["Holy Motors — Honeymooning"] and v["yours"] == [] and {"Spain", "Shown Before"} <= set(k["skip"]) and k["n"] == 7, k)
ck("and told as they're found", [t["artist"] for t in S._found_now["s1"]] == ["New"], S._found_now)
# how it was found, and what an artist shares with yours
class D2:
    def data(self, p, **q):
        n = ["Holy Motors", "Low", "Nearest", "Next"]
        if p == "/search/artist": return [{"id": n.index(q["q"]), "name": q["q"]}] if q["q"] in n else []
        if p.endswith("/related"): return [{"id": 2, "name": "Nearest"}, {"id": 1, "name": "Low"}, {"id": 3, "name": "Next"}]
        if p.endswith("/albums"): return [{"release_date": "1994-01-01", "record_type": "album", "title": "A", "genre_id": 1}]
        return [{"title": "Song", "artist": {"name": n[int(p.split("/")[2])]}, "album": {"title": "A", "cover_big": "http://c"}}]
T3 = {"Nearest": {"dream pop": 1.0, "rock": .9, "slowcore": .5}, "Holy Motors": {"dream pop": .8, "rock": 1.0}}
S._wall[:] = [curator_wall.Wall(D2(), lambda n: T3.get(n, {}))] if "curator_wall" in globals() else [S.curator_wall.Wall(D2(), lambda n: T3.get(n, {}))]
v = S.wall_view({"browse": True, "near": True, "fresh": True, "answers": ["Holy Motors — Honeymooning"], "n": 7, "turn": "s2"}); by = {x["artist"]: x for x in v["tiles"]}
ck("it says how many were near, and how many you have", v["info"] == {"near": 3, "had": 1}, v); ck("and where each came, with its decade and styles", by["Nearest"]["rank"] == 1 and by["Next"]["rank"] == 2 and by["Nearest"]["era"] == 1994 and by["Nearest"]["tags"][0] == "dream pop", by)
ck("what they share: telling styles only", S.about_artist({"artist": "Nearest", "from": ["Holy Motors"]}) == {"tags": ["dream pop", "slowcore", "rock"], "shared": ["dream pop"]}, S.about_artist({"artist": "Nearest", "from": ["Holy Motors"]}))
S.profile_action({"action": "new", "name": "Empty"}); ck("a new profile: nothing to go by yet, and none of the other's likes", S.wall_view({"browse": True}) == {"tiles": [], "around": []} and S.wall_like({}) == {"likes": []})
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
