"""python3 tests/test_genre.py  (no internet needed: any genre you type finds songs to start from)"""
import os, sys, tempfile
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-genre-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S, threads as T, wall
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
S.activate()
ck("spellings of one genre are one tag", [T.tag_name(x) for x in ("Ethio-Jazz", "synthpop", "K-Pop", "Drum & Bass", "Raï")] == ["ethio jazz", "synth pop", "k pop", "drum and bass", "rai"], [T.tag_name(x) for x in ("Ethio-Jazz", "synthpop", "K-Pop", "Drum & Bass", "Raï")])
ck("what isn't a genre isn't a tag", not any(T.tag_name(x) for x in ("2008 universal fire victim", "death by plane crash", "actors", "seen live")) and T.tag_name("big band") == "big band" and T.tag_name("city pop") == "city pop")
urls = []
ARTISTS = {"artists": [{"name": "Mulatu Astatke", "tags": [{"count": 9, "name": "ethio-jazz"}]}, {"name": "Unknown Person", "tags": [{"count": 5, "name": "ethio-jazz"}]},
                       {"name": "Hailu Mergia", "tags": [{"count": 4, "name": "ethio jazz"}, {"count": 2, "name": "jazz"}]}, {"name": "Wrong", "tags": [{"count": 8, "name": "jazz"}]}, {"name": "Voted Down", "tags": [{"count": -1, "name": "ethio-jazz"}]}, {"name": "フィッシュマンズ", "tags": [{"count": 3, "name": "ethio-jazz"}]}]}
answer = [ARTISTS]
T.MusicBrainz._fetch = lambda self, url: (urls.append(url), answer[0])[1]
mb = T.MusicBrainz(S.DATA / "cache" / "mbt"); ck("artists filed under it, most agreed on first", mb.by_tag("Ethio-Jazz") == [("Mulatu Astatke", 9), ("Unknown Person", 5), ("Hailu Mergia", 4), ("フィッシュマンズ", 3)], mb.by_tag("Ethio-Jazz")); ck("asked in both spellings", "ethio-jazz" in urls[0].replace("%2D", "-") .replace("%5C", "") and "ethio+jazz" in urls[0], urls)
FANS = {"Mulatu Astatke": 60000, "Hailu Mergia": 9000, "Unknown Person": 3, "フィッシュマンズ": 5000, "Getatchew Mekurya": 4000}
class DZ:
    ids = list(FANS)
    def data(self, p, **q):
        if p == "/search/artist": return [{"id": self.ids.index(q["q"]), "name": q["q"], "nb_fan": FANS[q["q"]]}] if q["q"] in FANS else [{"id": 99, "name": "Someone Else", "nb_fan": 10 ** 6}]
        n = self.ids[int(p.split("/")[2])]; return [{"title": "Best of " + n, "artist": {"name": n}, "album": {"title": "T", "cover_big": "http://x/c.jpg"}}]
S._wall[:] = [wall.Wall(DZ())]
r = S.wall_view({"genre": "Ethio-Jazz"}); ck("well-known ones lead, near-empty pages and namesakes stay out", r["tag"] == "ethio jazz" and r["songs"][0] == "Mulatu Astatke — Best of Mulatu Astatke" and len(r["songs"]) == 3 and not any("Unknown" in s or "Someone" in s for s in r["songs"]), r)
S.knowledge().put("artist:getatchew mekurya", "artist", "Getatchew Mekurya", "", 1970, {"ethio jazz": 1.0}, {}); r = S.wall_view({"genre": "ethio jazz"}); ck("and artists the Curator already knows by that tag", any("Getatchew" in s for s in r["songs"]), r)
def says(g, word):
    try: S.wall_view({"genre": g}); return False
    except ValueError as e: return word in str(e)
answer[0] = {"artists": []}; ck("a genre nobody has used says so", says("zzz qqq", "filed under"))
def off(self, url): raise OSError("offline")
T.MusicBrainz._fetch = off; T.time.sleep = lambda s: None; ck("offline says so", says("bluegrass", "reach")); ck("nonsense is refused", says("!!", "Type a genre"))
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
