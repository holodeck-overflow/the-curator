"""python3 tests/test_profiles.py  (no internet needed: albums and hearts belong to the profile that made them)"""
import json, os, sys, tempfile
from pathlib import Path
T = Path(tempfile.mkdtemp(prefix="curator-prof-"))
os.environ.update(CURATOR_DATA=str(T), HOME=str(T), CURATOR_APP="1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as S
bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("ok   " if ok else "FAIL ", what, "" if ok else more)


S.activate("main")
A, B, C = "albumsong01", "albumsong02", "albumsong03"
d = S.library() / "Albums/Roy Orbison/In Dreams (1963)"; d.mkdir(parents=True)
for i, v in enumerate((A, B, C), 1):
    (d / f"0{i} Song [{v}].m4a").write_bytes(b"x" * 50)
man = d / "album.json"; KEY = "Albums/Roy Orbison/In Dreams (1963)"
man.write_text(json.dumps({"deezer": 7, "artist": "Roy Orbison", "title": "In Dreams", "year": "1963", "tracks": [
    {"n": i, "title": f"Song {i}", "artist": "Roy Orbison", "duration": 100, "id": v, "sure": True, **({"feel": "love"} if i == 1 else {})} for i, v in enumerate((A, B, C), 1)]}))
S._LOCAL = None
check("an album from before belongs to the first profile", len(S.my_albums()) == 1)
check("with its heart", S.feel_map().get(A) == "love")
S.profile_action({"action": "new", "name": "Test"})
check("a new profile has no albums", S.my_albums() == [] and S.album_manifests() == [])
check("and none of the first one's hearts", not S.feel_map())

class Dz:                                         # the catalogue, standing in
    def get(self, path): return {"title": "In Dreams", "artist": {"name": "Roy Orbison"}, "release_date": "1963-07-01", "record_type": "album",
                                 "tracks": {"data": [{"title": f"Song {i}", "artist": {"name": "Roy Orbison"}, "duration": 100} for i in (1, 2, 3)]}}
S.dz = lambda: Dz()
S.album_jobs[7] = {}; S._get_album(7, S.profile_now())
m = json.loads(man.read_text())
check("adding it there too shares the files", m["owners"] == ["main", "test"] and [t["id"] for t in m["tracks"]] == [A, B, C], m.get("owners"))
check("and keeps the first one's heart in the file", m["tracks"][0].get("feel") == "love")
check("which the new one doesn't see", len(S.my_albums()) == 1 and not S.my_albums()[0]["tracks"][0]["feel"])
S.album_feel({"key": KEY, "id": B, "feel": "up"})
check("a thumb there is its own", S.feel_map().get(B) == "up")
S.activate("main")
check("and doesn't reach the first", S.feel_map().get(B) is None and S.feel_map().get(A) == "love")
S.album_feel({"key": KEY, "id": A, "feel": ""})
check("a heart can still be taken off", not S.feel_map().get(A))
S.delete_album({"key": KEY})
check("deleting it here leaves it there", man.is_file() and S.my_albums() == [])
(S.SIGNALS / "Mine 001.md").write_text(f'---\ntype: signal\nuid: u1\ntitle: Mine 001\nsignal: 1\ncreated: 2026-12-01T10:00:00\nsource: "Roy Orbison — Song 1"\nsource_id: {A}\ntags:\n  - music\n---\n\n# Mine 001\n\n## Signal\n\n| # | Track | Curator | You | Feel | Why |\n|---|---|---|---|---|---|\n| 1 | [Roy Orbison — Song 2](https://www.youtube.com/watch?v={B}) | 0.5 |  |  | w |\n\n## Your notes\n')
S.activate("test")
check("and it's still in the other", len(S.my_albums()) == 1)
S.delete_album({"key": KEY})
left = sorted(p.name for p in S.library().rglob("*.m4a"))
check("the last one out deletes the files, but not songs another profile's playlists use", not man.exists() and len(left) == 2 and not any(C in x for x in left), left)
print("All passed" if not bad else f"{bad} failed"); sys.exit(bool(bad))
