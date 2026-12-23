"""python3 tests/test_shelves.py  (no internet needed: albums to suggest, and the year each first came out)"""
import datetime, os, sys, tempfile, time
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-shelves-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S, shelves as A, store, threads as T, wall
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
rec = lambda i, t, d, fans=10, kind="album": {"id": i, "title": t, "release_date": d, "fans": fans, "record_type": kind, "cover_big": f"https://cdn-images.dzcdn.net/images/cover/c{i}/500x500-000000-80-0-0.jpg"}
m = A.records([rec(1, "In Dreams", "2019-01-01"), rec(2, "In Dreams (Deluxe Edition)", "2007-01-01", 99), rec(3, "In Dreams: Greatest Hits", "1987-01-01"), rec(4, "Live at the Roxy", "1990-01-01"), rec(5, "Merry Christmas", "1990-01-01"), rec(6, "Oh", "1990-01-01", kind="single")])
ck("one of each, plainest edition, no best-ofs or live or Christmas", [(a["id"], a["fans"], a["release_date"]) for a in m.values()] == [(1, 99, "2007-01-01")], m)
ck("a record that only exists as an anniversary edition still counts", [A.bare(a["title"]) for a in A.records([rec(1, "The Velvet Underground & Nico (45th Anniversary)", "2012-01-01"), rec(2, "Rumours - Super Deluxe", "2013-01-01")]).values()] == ["The Velvet Underground & Nico", "Rumours"])
f = {A.key("Mystery Girl"): (1989, True), A.key("Later"): (2020, True)}
ck("the first year, only ever earlier", A.first_year(f, "Mystery Girl (Expanded Edition)", "2007") == "1989" and A.first_year(f, "Later", "2001") == "2001" and A.first_year({}, "X", "2007") == "2007" and A.first_year(None, "X", "") == "" and A.first_year(f, "Mystery Girl", "1970") == "1989")
# MusicBrainz
asked = []
RG = {"release-group-count": 4, "release-groups": [{"title": "In Dreams", "primary-type": "Single", "first-release-date": "1962-02"}, {"title": "In Dreams", "primary-type": "Album", "first-release-date": "1963-07"},
      {"title": "Mystery Girl", "primary-type": "Album", "first-release-date": "1989-01-31"}, {"title": "Mystery Girl", "primary-type": "Album", "secondary-types": ["Demo"], "first-release-date": "1985"}]}
down = [False]
def fetch(url):
    asked.append(url)
    if down[0]: raise OSError("no")
    if "release-group" in url: return RG if "orb" in url else {"release-groups": [{"title": "Classic", "primary-type": "Album", "first-release-date": "1971"}], "release-group-count": 1}
    return {"artists": [{"id": "orb", "name": "Roy Orbison"}]} if "Orbison" in url else {"artists": [{"id": "near", "name": "Near One"}]} if "Near" in url else {"artists": [{"id": "z", "name": "Someone Else"}]}
T.MusicBrainz._fetch = lambda self, url: fetch(url); nap = time.sleep; time.sleep = lambda s: None
mb = T.MusicBrainz(S.DATA / "cache" / "mbx")
ck("albums before singles and demos of the same name", mb.first_records("Roy Orbison", A.key) == {A.key("In Dreams"): (1963, True), A.key("Mystery Girl"): (1989, True)})
ck("someone it doesn't know", mb.first_records("Nobody", A.key) == {})
# the catalogue
NAMES = ["Roy Orbison", "Holy Motors", "Near One", "Near Two", "Got Already", "Relaxing Piano Music", "Turned Down", "Huge Box"]
ALB = {0: [rec(10, "In Dreams", "2019-01-01", 50), rec(11, "Mystery Girl", "2007-01-01", 900), rec(12, "Crying", "2006-01-01", 700), rec(13, "Greatest Hits", "1990-01-01", 9999)],
       1: [rec(20, "Slow Sundown", "2018-02-16", 40), rec(21, "Heaven's Night", (datetime.date.today() - datetime.timedelta(60)).isoformat(), 80)],
       2: [rec(30, "Classic", "1994-01-01", 500), rec(31, "Lesser", "1996-01-01", 5), rec(32, "Just Out", datetime.date.today().isoformat(), 9000)], 3: [rec(40, "Other One", "2001-01-01", 5)], 4: [rec(50, "Mine", "1999-01-01")],
       6: [rec(70, "No Thanks", "1999-01-01", 9)], 7: [rec(80, "Everything", "1999-01-01", 9)]}
class DZ:
    def get(self, p, **q):
        i = int(p.split("/")[2]); a = NAMES[i // 10 - 1 if i >= 20 else 0] if i >= 10 else ""
        a = next(NAMES[k] for k, v in ALB.items() if any(x["id"] == i for x in v))
        return {"nb_tracks": 60 if i == 80 else 10, "tracks": {"data": [{"title": n, "rank": r, "duration": 200, "id": i * 100 + r, "preview": "http://p", "artist": {"name": a}} for n, r in (("Crying", 9), ("Deep Cut", 5), ("Quiet", 1))]}}
    def data(self, p, **q):
        b = p.split("/")
        if p == "/search/artist": return [{"id": NAMES.index(q["q"]), "name": q["q"]}] if q["q"] in NAMES else []
        if p == "/search": return [{"title": "Crying (Remastered)", "artist": {"name": "Roy Orbison"}, "album": {"id": 13, "title": "Greatest Hits"}}, {"title": "Crying", "artist": {"name": "Roy Orbison"}, "album": {"id": 12, "title": "Crying (Remastered)"}},
                                   {"title": "Crying", "artist": {"name": "A Cover Band"}, "album": {"id": 10, "title": "In Dreams"}}] if "Crying" in q["q"] else []
        if b[3] == "related": return [{"id": i, "name": NAMES[i]} for i in (2, 3, 4, 5, 6, 7)]
        if b[3] == "albums": return ALB.get(int(b[2]), [])
        return []
W = wall.Wall(DZ()); sh = A.Shelves(W, mb); me = A.same("Roy Orbison", "Mystery Girl")
love = {"Roy Orbison": [("Crying", 3, "which you loved")], "Holy Motors": [("Unknown Song", 2, "which you gave a thumbs up")], "Not There": [("X", 3, "y")]}
c = {x["artist"]: x for x in sh.deep(love, {me}, known={S.song_key("Roy Orbison — Crying")})}
o = c.get("Roy Orbison", {}); ck("deeper: the album a loved song is really on, not a best-of", o.get("title") == "Crying" and o["why"] == "Has “Crying”, which you loved" and o["song"] == "Deep Cut", o)
h = c.get("Holy Motors", {}); ck("or their best-loved one", h.get("title") == "Heaven's Night" and h["why"] == "By the artist of “Unknown Song”, which you gave a thumbs up", h)
c = {x["artist"]: x for x in sh.deep(love, {me, A.same("Roy Orbison", "Crying")})}; ck("have that: another, with its first year", c["Roy Orbison"]["title"] == "In Dreams" and c["Roy Orbison"]["year"] == "1963" and "whose album you have" in c["Roy Orbison"]["why"], c["Roy Orbison"])
c = {x["artist"]: x for x in sh.evening(["Roy Orbison", "Holy Motors"], ["Got Already", "Turned Down"])}
ck("a whole evening: their best-loved older album, no filler, no box sets, nobody you have", set(c) == {"Near One", "Near Two"} and c["Near One"]["title"] == "Classic" and c["Near One"]["year"] == "1971" and c["Near One"]["why"].startswith("Near ") and " and " in c["Near One"]["why"], c)
c = sh.lately(["Holy Motors", "Roy Orbison"]); ck("new by an artist you keep", [x["title"] for x in c] == ["Heaven's Night"] and c[0]["why"].endswith("by an artist you keep"), c)
ck("nor again once you have it", not sh.lately(["Holy Motors"], {A.same("Holy Motors", "Heaven's Night")}))
# in the app
S.activate(); v = "AAAAAAAAAA"
rows = "\n".join(f"| {i} | [{l}](https://www.youtube.com/watch?v={v}{i}) | 0.50 |  | {f} | w |" for i, (l, f) in enumerate([("Roy Orbison — Crying", "love"), ("Holy Motors — Unknown Song", "up"), ("Got Already — Song", "up")], 1))
store.write(S.SIGNALS / "List 001.md", f"---\ntype: signal\nuid: 000000000001\ntitle: List 001\nsignal: 1\ncreated: 2026-12-01\nsource: \"Low — Sunflower\"\nsource_id: SSSSSSSSSSS\n---\n\n# List\n\n## Signal\n\n{S.TABLE_HEAD[0]}\n{S.TABLE_HEAD[1]}\n{rows}\n")
d = S.albums_root() / "Roy Orbison" / "Mystery Girl (2007)"; d.mkdir(parents=True)
store.write_json(d / "album.json", {"deezer": 11, "artist": "Roy Orbison", "title": "Mystery Girl", "year": "2007", "added": "2026-12-20", "tracks": [{"n": 1, "title": "You Got It", "artist": "Roy Orbison", "id": "OOOOOOOOOO1", "feel": "love"}]}, keep=False)
S._wall[:] = [W]; S._mb[:] = [(time.time(), mb)]; S.cover_ahead = lambda *a: None
class F:
    def mine(self, a, known): return []
    def build(self, **k): return [{"artist": "Brand New", "title": "Single One", "art": "https://cdn-images.dzcdn.net/images/cover/z/500x500-000000-80-0-0.jpg", "why": "Album: Hello, Oct 2026 · near Holy Motors", "album": "Hello", "out": "2026-10-16", "kind": "Album", "young": True, "record": 901}, 
                                   {"artist": "One Song", "title": "S", "art": "https://cdn-images.dzcdn.net/images/cover/y/500x500-000000-80-0-0.jpg", "why": "Single: S, Oct 2026", "album": "S", "out": "2026-10-16", "kind": "Single", "record": 902}]
S.the_fresh = lambda: F()
ck("hearts on album songs count", S.shelf_taste(S.all_signals())["Roy Orbison"][-1][0] == "You Got It", S.shelf_taste(S.all_signals()))
v = S.shelves_view(); ck("the first look starts it and says so", v["busy"])
for _ in range(100):
    v = S.shelves_view()
    if not v["busy"]: break
    nap(.1)
R = v["rows"]; T_ = lambda k: [x["title"] for x in R.get(k, [])]
ck("three rows", "Hello" in T_("new") and "Heaven's Night" in T_("new") and "S" not in T_("new") and "Crying" in T_("deep") and "Classic" in T_("evening") and not set(T_("new")) & set(T_("deep")), R)
ck("why a new one is there", next(x for x in R["new"] if x["title"] == "Hello")["why"] == "New band · Oct 2026 · near Holy Motors", R["new"]); ck("nothing the page doesn't need", set(R["deep"][0]) <= {"id", "artist", "title", "year", "art", "why", "song", "type"})
n0 = len(asked); S.shelves_view(); ck("kept for the day", len(asked) == n0 and not S._shelving[S.profile_now()]["on"])
S.shelf_no({"artist": "Near One", "album": "Classic", "on": True}); S.shelf_no({"artist": "Roy Orbison", "album": "Crying", "on": True}); R = S.shelves_view()["rows"]
ck("not for me: gone, and in a note", "Classic" not in T_("evening") and "Crying" not in T_("deep") and "- Near One — Classic" in store.read(S.SIGNALS / S.PASSED_NOTE), R)
k = S.read_json(S.shelves_file(), {}); k["at"] = 1; assert k["v"] == 2; store.write_json(S.shelves_file(), k); S._shelving.clear(); v = S.shelves_view(); ck("yesterday's rows stay up while today's are found", not v["busy"] and v["rows"]["evening"], v)
while S._shelving[S.profile_now()]["on"]: nap(.05)
R = S.shelves_view()["rows"]; ck("an artist you turned down doesn't come back; one of yours can, with another album", not [x for x in R["evening"] if x["artist"] == "Near One"] and T_("deep").count("In Dreams") == 1, R)
S.shelf_no({"artist": "Near One", "album": "Classic", "on": False}); ck("undo", "Classic" not in store.read(S.SIGNALS / S.PASSED_NOTE)); ck("the note isn't a playlist", len(S.all_signals()) == 1)
S.album_years(); a = S.my_albums()[0]; ck("your albums: the first year, in the same folder", a["year"] == "1989" and a["key"].endswith("Mystery Girl (2007)") and S.read_json(d / "album.json", {})["year"] == "2007", a)
S.dz = lambda: DZ(); ck("and on an artist's page", S.disco_years(0, "Roy Orbison") == {"10": "1963", "11": "1989"}, S.disco_years(0, "Roy Orbison"))
down[0] = True; m = S.read_json(d / "album.json", {}); m.pop("first"); store.write_json(d / "album.json", m, keep=False); S._years_tried.clear(); import shutil; shutil.rmtree(S.DATA / "cache" / "mbx"); (S.DATA / "cache" / "mbx").mkdir(); S.album_years()
ck("MusicBrainz down: left for later", "first" not in S.read_json(d / "album.json", {}) and S.my_albums()[0]["year"] == "2007" and S.disco_years(0, "Roy Orbison") == {})
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
