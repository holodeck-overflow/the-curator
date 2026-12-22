"""python3 tests/test_start.py  (no internet needed: bringing your history, and the wall)"""
import csv, io, json, os, plistlib, sys, tempfile, threading, urllib.error, zipfile
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-start-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import history as H, server as S, wall as W
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
tmp = tempfile.mkdtemp()
def put(name, data):
    p = os.path.join(tmp, name); open(p, "wb").write(data if isinstance(data, bytes) else data.encode()); return p
def read(name, data):
    p = H.Plays(); H.read_file(put(name, data), name, p); return p.result()

long_ = [dict(ts="2024", ip_addr="1.2.3.4", ms_played=ms, master_metadata_track_name=t, master_metadata_album_artist_name=a) for a, t, ms, n in
         [("Mazzy Star", "Fade Into You - Remastered", 200000, 9), ("Mazzy Star", "Fade Into You", 200000, 3), ("Slowdive", "Alison", 200000, 6), ("Low", "Sunflower", 5000, 8), ("Low", "Words", 90000, 2), ("Broadcast", "Tears in the Typing Pool", 90000, 1), (None, None, 90000, 4)] for _ in range(n)]
r = read("Streaming_History_Audio_2023-2024_1.json", json.dumps(long_))
ck("Spotify, whole history: reissues are one song, short plays and gaps left out", r["source"] == "Spotify" and r["songs"][0] == ["Mazzy Star — Fade Into You", 12] and r["plays"] == 21, r)
ck("nothing but totals is kept", "1.2.3.4" not in json.dumps(r) and set(r) == {"source", "added", "plays", "artists", "songs"})
r = read("StreamingHistory_music_0.json", json.dumps([dict(endTime="x", artistName="Low", trackName="Words", msPlayed=90000)] * 4))
ck("Spotify, last year", r["artists"] == [["Low", 4]] and r["source"] == "Spotify", r)
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    z.writestr("My Spotify Data/Spotify Extended Streaming History/Streaming_History_Audio_2024_1.json", json.dumps(long_))
    z.writestr("My Spotify Data/Streaming_History_Video_2024.json", json.dumps(long_)); z.writestr("My Spotify Data/Userdata.json", "{}"); z.writestr("ReadMe.pdf", "x")
r = read("my_spotify_data.zip", b.getvalue()); ck("the zip as it comes, videos left out", r["plays"] == 21, r)
yt = [dict(header="YouTube Music", title="Watched Alison", titleUrl="u", subtitles=[dict(name="Slowdive - Topic")]), dict(header="YouTube", title="Watched a cat", titleUrl="u", subtitles=[dict(name="Cats")]), dict(header="YouTube", title="Watched Words", titleUrl="u", subtitles=[dict(name="Low - Topic")]), dict(header="YouTube Music", title="Watched gone", titleUrl="u")]
r = read("watch-history.json", json.dumps(yt)); ck("YouTube Music, not the cat videos", sorted(s for s, _ in r["songs"]) == ["Low — Words", "Slowdive — Alison"], r)
r = read("Library.xml", plistlib.dumps({"Tracks": {"1": {"Name": "Alison", "Artist": "Slowdive", "Play Count": 7}, "2": {"Name": "Never", "Artist": "Low"}, "3": {"Name": "Pod", "Artist": "P", "Podcast": True, "Play Count": 9}}})); ck("an iTunes library", r["songs"] == [["Slowdive — Alison", 7]] and r["source"] == "Apple Music", r)
r = read("x.csv", '\ufeffTrack Name,Artist Name(s),Plays\n"Words, words",Low;Someone,3\n'); ck("a CSV", r["songs"] == [["Low — Words, words", 3]], r)
for name, data, says in [("watch-history.html", "<html>", "JSON"), ("a.json", "[{", "Couldn’t read"), ("b.zip", b"PK\x03\x04junk", "")]:
    try: x = read(name, data); ck(f"{name} is turned down kindly", not x["songs"], x)
    except ValueError as e: ck(f"{name} is turned down kindly", says in str(e), e)
def lb(u):
    if "/nobody/" in u: raise urllib.error.HTTPError(u, 404, "", {}, None)
    if "artists?" in u: return {"payload": {"artists": [dict(artist_name=a, listen_count=n) for a, n in (("Low", 50), ("Slowdive", 40), ("Can", 9))]}}
    return {"payload": {"recordings": [dict(artist_name="Low", track_name="Words", listen_count=12)] if "offset=0" in u else []}}
r = H.from_name("listenbrainz", "me", get=lb).result(); ck("ListenBrainz by name", r["artists"][0] == ["Low", 50] and r["songs"] == [["Low — Words", 12]], r)
try: H.from_name("listenbrainz", "nobody", get=lb); ck("no such name", False)
except ValueError as e: ck("no such name", "No one called" in str(e))
lf = lambda u: {"topartists": {"artist": [dict(name="Low", playcount="50")]}} if "gettopartists" in u else {"toptracks": {"track": [dict(name="Words", playcount="12", artist=dict(name="Low"))] if "page=1" in u else []}}
r = H.from_name("lastfm", "me", "k", get=lf).result(); ck("Last.fm by name", r["songs"] == [["Low — Words", 12]] and r["artists"] == [["Low", 50]], r)
try: H.from_name("lastfm", "me", "", get=lf); ck("Last.fm without a key", False)
except ValueError as e: ck("Last.fm without a key", "key" in str(e))

# through the app, in two pieces
raw = json.dumps(long_).encode()
S.profiles_data(); S.activate()
S.history_file("a.json", io.BytesIO(raw), len(raw), True, False); v = S.history_file("b.json", io.BytesIO(raw), len(raw), False, True)
ck("two files add up", v["plays"] == 42 and v["source"] == "Spotify", v)
h = H.load(S.LISTENS)
ck("what it does: likes, songs you know, threads", H.favourites(h) == ["Mazzy Star", "Slowdive"] and "Low — Words" in H.known(h) and [e["weight"] for e in H.evidence(h)] == [1, 1], (H.favourites(h), H.known(h)))
ck("the wall from it", S.wall_view({"history": True})["tiles"][0] == {"artist": "Mazzy Star", "title": "Fade Into You", "why": "24 plays"}, S.wall_view({"history": True}))
ck("others next time", [t["artist"] for t in S.wall_view({"history": True, "seen": ["Mazzy Star"]})["tiles"]][0] == "Slowdive")
S.profile_action({"action": "new", "name": "Other"}); ck("each profile has its own", S.history_action({"action": "status"}) == {"key": False}, S.history_action({}))
S.profile_action({"action": "switch", "id": "main"}); ck("still there", S.history_action({})["plays"] == 42)

# the wall, on a small made-up map
REL = {"A": ["X", "B2", "Farm", "Old"], "B": ["X", "Y", "A"], "X": ["N1", "N2", "Low"]}
NAMES = sorted({x for k, v in REL.items() for x in [k, *v]}); ID = {n: i + 1 for i, n in enumerate(NAMES)}
ERA = {"Old": 1950}
class DZ:
    def data(self, path, **q):
        if path == "/search/artist": return [{"id": ID[q["q"]], "name": q["q"]}] if q["q"] in ID else []
        aid = int(path.split("/")[2]); n = NAMES[aid - 1]
        if path.endswith("related"): return [{"id": ID[x], "name": x} for x in REL.get(n, [])]
        if path.endswith("albums"): return [{"release_date": f"{2020 if n == 'Farm' else ERA.get(n, 1991)}-01-01", "record_type": "album", "title": "T", "genre_id": 1}] * (70 if n == "Farm" else 2)
        return [{"title": f"Song by {n}", "artist": {"name": n}, "album": {"title": "T", "cover_big": f"https://c/{n}/500x500-000000-80-0-0.jpg"}}]
w = W.Wall(DZ(), lambda n: {"dreamy": 1.0} if n == "Y" else {})
t = [x["artist"] for x in w.build(answers=["A — a", "B — b"], years=(1990, 1999), n=6)]
ck("near two answers first, wrong years last, filler gone, answers themselves left out", t[0] == "X" and t[-1] == "Old" and not {"Farm", "A", "B"} & set(t), t)
ck("a mood moves its artists up", [x["artist"] for x in w.build(answers=["A — a", "B — b"], tags=["dreamy"], n=2)][:2] == ["X", "Y"])
S._wall[:] = [w]
ck("a tap brings neighbours; with a history, only ones new to you", [x["artist"] for x in S.wall_view({"loved": ["X — x"], "history": True, "n": 3})["tiles"]] == ["N1", "N2"], S.wall_view({"loved": ["X — x"], "history": True, "n": 3}))
ck("gathering ahead", S.wall_view({"answers": ["A — a"], "warm": True}) == {"ok": True})
ck("unknown artists don't break it", w.build(answers=["Nobody — x"]) == [])
for d in ({}, {"answers": "x"}, {"answers": ["A — a"], "years": ["a", 1]}):
    try: S.wall_view(d); ck("nonsense is refused", False, d)
    except ValueError: ck("nonsense is refused", True)
S.history_action({"action": "forget"}); ck("forgotten", H.load(S.LISTENS) is None)
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
