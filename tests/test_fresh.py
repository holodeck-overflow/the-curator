"""python3 tests/test_fresh.py  (no internet needed: who near your taste just put something out)"""
import datetime, os, sys, tempfile, time
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-fresh-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S, fresh, store, threads as T, wall
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
NOW = datetime.date(2026, 12, 23)
def rec(i, title, date, kind="album"): return {"id": i, "title": title, "release_date": date, "record_type": kind, "cover_big": f"https://cdn-images.dzcdn.net/images/cover/c{i}/500x500-000000-80-0-0.jpg", "genre_id": 1}
motors = [rec(1, "Slow Sundown", "2018-02-16"), rec(2, "Horse", "2020-10-16"), rec(3, "Superstar", "2022-09-16", "single"), rec(4, "Heaven's Night", "2026-10-16"), rec(5, "Tough Crush", "2026-06-30", "single")]
n = lambda a, **k: fresh.new_record(a, NOW, **k)
r = n(motors); ck("Holy Motors, back after four years: the album, not its single", r and r["title"] == "Heaven's Night" and r["kind"] == "Album" and r["first"] == 2018 and not r["young"], r)
ck("nothing lately: no", n(motors[:3]) is None); ck("not out yet: no", n([rec(1, "A", "2022-01-01"), rec(2, "Next", "2027-02-01")]) is None)
old = [rec(1, "Five Leaves Left", "1969-07-03"), rec(2, "Pink Moon", "1972-02-25")]
ck("reissues and live tapes aren't new", n(motors[:3] + [rec(9, "Horse", "2026-05-01"), rec(8, "Slow Sundown (Deluxe Edition)", "2026-05-02"), rec(7, "Live in Tartu", "2026-05-03")]) is None)
ck("nor is an archive find by someone long quiet", n(old + [rec(3, "The Making of It", "2026-07-25")]) is None); ck("unless it's an artist of yours", n(old + [rec(3, "The Making of It", "2026-07-25")], own=True) is not None)
ck("a band that just began is a new one", n([rec(1, "First", "2026-03-01", "ep")])["young"] and n([rec(1, "First", "2026-03-01", "ep")])["kind"] == "EP")
mk = lambda *t, y=1962: [rec(i, x, f"{y + i}-01-01") for i, x in enumerate(t)]
kinks = mk("Kinks", "Face to Face", "Something Else", "Arthur", "Lola") + [rec(50, "The Kink Kronikles", "2026-01-28"), rec(51, "Best Of", "2021-01-01"), rec(52, "Kinks (Deluxe)", "2018-01-01"), rec(53, "Phobia", "2019-01-01"), rec(54, "Muswell", "2020-01-01")]
ck("a 1960s catalogue coming round again isn't new", n(kinks) is None); ck("unless the record is known to be new", (n(kinks + [rec(60, "Really New", "2026-09-01")], title="Really New") or {}).get("title") == "Really New")
late = [rec(i, t, f"20{10 + i}-01-01") for i, t in enumerate(["Music Legends", "Best of 1959", "The Hits (Remastered)", "Twang", "Live in 1961", "Rebel Rouser", "Collection", "Tour '64"])]
ck("nor one that only seems young", n(late + [rec(90, "King of Rock Guitar", "2026-10-30")]) is None)
for t in ["Soleil rouge (Bande originale du film)", "Best NINO ROTA Vol.3 (Remastered 2026)", "Herman's Hermits On Tour (Mono)", "Four Classic Albums Plus", "Atlantic Soul Legends", "Get On Up (Original Motion Picture Soundtrack)", "Origins 1971-1978", "Boots (Remix)"]: ck("not new: " + t, fresh.reissue(t))
for t in ["Heaven's Night", "Real Life Evolution", "Is This All There Is?", "7 Days", "Boring", "Lacuna"]: ck("could be: " + t, not fresh.reissue(t))
score = [dict(rec(i, f"Score {i}", f"{2015 + i}-01-01"), genre_id=173) for i in range(6)]; ck("nor a film composer's shelf", n(score + [rec(80, "Theme", "2026-05-01")]) is None)
ck("a song mill isn't a band", n([rec(i, f"Song {i}", f"2026-{1 + i % 12:02d}-01", "single") for i in range(14)]) is None)
# the walk: Mazzy Star -> Hope Sandoval -> Holy Motors, two steps out
today = datetime.date.today(); ago = lambda d: (today - datetime.timedelta(days=d)).isoformat(); yr = lambda y: f"{today.year - y}-05-01"
NAMES = ["Mazzy Star", "Hope Sandoval", "Old Hand", "Holy Motors", "New Band", "Tagged Only", "Heard Lately", "Tiny", "Yours", "Relaxing Piano Music", "Namesake"]
REL = {0: [1, 2], 1: [3, 4, 9], 2: [4]}
ALB = {1: [rec(11, "Bavarian", yr(20))], 2: [rec(21, "Then", yr(30))], 3: [rec(31, "Horse", yr(6)), rec(32, "Heaven's Night", ago(60))], 4: [rec(41, "Hello", ago(20), "ep")], 5: [rec(51, "Filed", ago(100))], 6: [rec(61, "Listened", ago(30))],
       7: [rec(71, "Small", ago(5))], 8: [rec(81, "Mine", yr(3)), rec(82, "Mine Again", ago(40))], 9: [rec(91, "Calm", ago(3))]}
asked = []
class DZ:
    def data(self, p, **q):
        asked.append(p); b = p.split("/")
        if p == "/search/artist": return [{"id": NAMES.index(q["q"]), "name": q["q"], "nb_fan": 5 if q["q"] == "Tiny" else 900}] if q["q"] in NAMES else []
        if b[3] == "related": return [{"id": i, "name": NAMES[i], "nb_fan": 900} for i in REL.get(int(b[2]), [])]
        if b[3] == "albums": return ALB.get(int(b[2]), [])
        i = int(b[2]); a = NAMES[i // 10]
        return [{"id": i * 10, "title": "Intro", "duration": 40, "rank": 9e5, "artist": {"name": a}}, {"id": i * 10 + 1, "title": "The One", "duration": 200, "rank": 5e5, "artist": {"name": a}, "preview": "http://p"}, {"id": i * 10 + 2, "title": "Deep Cut", "duration": 200, "rank": 1e5, "artist": {"name": a}}]
class MB:
    def newly(self, t): return [("Tagged Only", ""), ("Tiny", "")] if t == "dream pop" else []
lately = {"payload": {"releases": [{"artist_credit_name": "Heard Lately", "release_name": "Listened", "release_tags": ["Dream-Pop", "slowcore"], "release_group_primary_type": "Album"}, {"artist_credit_name": "Small Label", "release_name": "x", "release_tags": ["dream pop"], "release_group_primary_type": "Album", "release_group_secondary_type": "Live"}, {"artist_credit_name": "Elsewhere", "release_tags": ["techno"]}, {"artist_credit_name": "Untagged"}]}}
urls = []
F = fresh.Fresh(wall.Wall(DZ(), lambda n: {"dream pop": 1.0, "rock": 1.0} if n == "Mazzy Star" else {}), MB(), S.DATA, lambda u: (urls.append(u), lately)[1])
came = []; t = F.build(answers=["Mazzy Star — Fade Into You"], skip=["Yours"], found=came.append, wait=True); by = {x["artist"]: x for x in t}
ck("found two steps out, by style, and by what came out lately", set(by) == {"Holy Motors", "New Band", "Tagged Only", "Heard Lately"}, list(by))
h = by.get("Holy Motors", {}); ck("with the new record's cover, its best-known song, and why", h.get("title") == "The One" and h["album"] == "Heaven's Night" and "/c32/" in h["art"] and h["why"].startswith("Album: Heaven's Night, ") and "near Hope Sandoval" in h["why"], h)
ck("covers start coming straight away", len(came) == 4); ck("new bands are marked", by["New Band"]["young"] and by["New Band"]["kind"] == "EP" and not by["Holy Motors"].get("young") is None)
F.build(answers=["Mazzy Star — Fade Into You"], wait=True); ck("ListenBrainz is asked once a day", len(urls) == 1 and "days=90" in urls[0], urls)
t = F.build(answers=["Mazzy Star — Fade Into You"], own=["Yours"]); ck("your own artists' new records, when they may be there", "Yours" in {x["artist"] for x in t}, [x["artist"] for x in t])
n0 = len(urls); (F.cache / "lately.json").unlink(); ck("while you wait, the slow place isn't asked", "Heard Lately" not in {x["artist"] for x in F.build(answers=["Mazzy Star — Fade Into You"])} and len(urls) == n0); F.lately()
F3 = fresh.Fresh(F.wall, era_of=lambda a: 1961 if a == "Hope Sandoval" else None); ck("someone known to be from long ago isn't looked up", F3.build(answers=["Mazzy Star — Fade Into You"]) == [] or "Hope Sandoval" not in {x["artist"] for x in F3.build(answers=["Mazzy Star — Fade Into You"])})
F2 = fresh.Fresh(F.wall, None, None, lambda u: 1 / 0); ck("both extra places down: the map still works", {"Holy Motors", "New Band"} <= {x["artist"] for x in F2.build(answers=["Mazzy Star — Fade Into You"])})
# MusicBrainz's questions
q = []; T.MusicBrainz._fetch = lambda s, u: (q.append(__import__("urllib.parse", fromlist=["x"]).unquote_plus(u)), {"release-groups": [{"title": "X", "artist-credit": [{"name": "A Band"}]}, {"artist-credit": [{"name": "Various Artists"}]}], "artists": [{"name": "Began"}, {"name": "A Band"}]})[1]
ck("new records and new bands by style", T.MusicBrainz(S.DATA / "cache" / "x").newly("dream pop", NOW) == [("A Band", "X"), ("Began", "")] and "firstreleasedate:[2025-12-21 TO 2026-12-28]" in q[0] and "begin:[2019 TO 2026]" in q[1] and 'tag:"dream' in q[0] and 'pop"' in q[0], q)
# on the page
S.activate(); rows = "\n".join(f"| {i} | [{l}](https://www.youtube.com/watch?v={v}) | 0.50 |  | {f} | w |" for i, (l, v, f) in enumerate([("Mazzy Star — Fade Into You", "AAAAAAAAAA1", "love"), ("Yours — Song", "AAAAAAAAAA2", "love"), ("Low — Words", "AAAAAAAAAA3", "up")], 1))
store.write(S.SIGNALS / "List 001.md", f"---\ntype: signal\nuid: 000000000001\ntitle: List 001\nsignal: 1\ncreated: 2026-12-01\nsource: \"Low — Sunflower\"\nsource_id: SSSSSSSSSSS\n---\n\n# List\n\n## Signal\n\n{S.TABLE_HEAD[0]}\n{S.TABLE_HEAD[1]}\n{rows}\n")
S._wall[:] = [F.wall]; S.the_fresh = lambda: F
v = S.wall_view({"browse": True, "new": True, "fresh": True}); ck("Discover, New releases", {"Holy Motors", "New Band"} <= {x["artist"] for x in v["tiles"]} and "Yours" not in {x["artist"] for x in v["tiles"]} and "preview" not in v["tiles"][0] and v["yours"], v)
v = S.wall_view({"browse": True, "new": True, "fresh": False}); ck("New to me off: Yours comes in", "Yours" in {x["artist"] for x in v["tiles"]}, [x["artist"] for x in v["tiles"]])
class Ears:
    def profile(self, ids): return {"vec": [1]}
    def score(self, c, p, limit=0, seconds=0):
        for x in c: x["sound"] = .9 if x["artist"] == "Heard Lately" else -.5
S.EARS = Ears(); extra = [(100 + i, f"Band {i}") for i in range(8)]
ok = S.gather_fresh(); kept = S.read_json(S.fresh_file(), {}); ck("gathered ahead of time", ok and len(kept["tiles"]) >= 4, kept)
asked.clear(); S.read_json(S.fresh_file(), {}); kept["tiles"] = kept["tiles"] + [dict(kept["tiles"][0], artist=f"More {i}") for i in range(10)]; store.write_json(S.fresh_file(), kept)
v = S.wall_view({"browse": True, "new": True, "fresh": True}); ck("so the page has it at once", len(v["tiles"]) >= 8 and not [a for a in asked if "albums" in a], asked[:5])
asked.clear(); v = S.wall_view({"browse": True, "new": True, "fresh": True, "seen": ["More 1"]}); ck("Show others: the rest of them, at once too", len(v["tiles"]) >= 8 and "More 1" not in {x["artist"] for x in v["tiles"]} and not asked, asked)
v = S.wall_view({"browse": True, "new": True, "fresh": False}); ck("New to me off is there at once as well, your own among them", v["tiles"][0]["artist"] == "Yours" and not asked, [x["artist"] for x in v["tiles"]])
v = S.wall_view({"browse": True, "new": True, "fresh": True, "turn": "t1", "seen": [f"More {i}" for i in range(9)]}); ck("seen them all: it looks afresh, and says what it finds as it goes", any("albums" in a for a in asked) and {x["artist"] for x in S._found_now["t1"]} == {x["artist"] for x in v["tiles"]} != set(), v)
k2 = dict(kept); k2.pop("v"); store.write_json(S.fresh_file(), k2); ck("what an older version gathered isn't used", S.fresh_ready([], set(), 8) is None)
kept["at"] = time.time() - 40 * 3600; store.write_json(S.fresh_file(), kept); ck("yesterday's isn't today's", S.fresh_ready([], set(), 8) is None)
r = S.wall_keep({"songs": [{"artist": "Holy Motors", "title": "The One", "why": h["why"]}, {"artist": "New Band", "title": "The One", "why": "x"}, {"artist": ""}]}); s = next(x for x in S.all_signals() if x["file"] == r["file"])
ck("kept as a playlist, waiting to be found", r["songs"] == 2 and s["title"].startswith("New releases 0") and all(t["pending"] for t in s["tracks"]) and "Heaven's Night" in s["tracks"][0]["why"], s)
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
