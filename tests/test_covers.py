"""python3 tests/test_covers.py  (no internet needed: covers and previews through a running server)"""
import http.client, io, os, sys, tempfile, threading, urllib.error, urllib.parse
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-covers-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1", CURATOR_PORT="8797")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
srv = S.QuietServer(("127.0.0.1", S.PORT), S.partial(S.Handler, directory=str(S.HERE))); threading.Thread(target=srv.serve_forever, daemon=True).start()
def get(path):
    c = http.client.HTTPConnection("127.0.0.1", S.PORT, timeout=9); c.request("GET", path); r = c.getresponse(); return r.status, dict(r.getheaders()), r.read()
import json, time
JPG = b"\xff\xd8\xffpicture"
u = lambda h, n=500: f"https://cdn-images.dzcdn.net/images/cover/{h}/{n}x{n}-000000-80-0-0.jpg"
P = lambda *a, more="": "/api/img?u=" + urllib.parse.quote(u(*a), safe="") + more
calls, lag = [], {}
def net(answers):
    def f(req, timeout=15):
        url = req.full_url; calls.append(url)
        k = next(k for k in answers if k in url); a = answers[k]
        time.sleep(lag.get(k, 0))
        if callable(a): a = a(url)
        if isinstance(a, Exception): raise a
        r = io.BytesIO(a if isinstance(a, bytes) else json.dumps(a).encode()); r.headers = {}; return r
    S.net_open = f
def room(**k):
    for n, r in S.ROOM.items(): r.burst, r.every, r.left, r.at = *k.get(n, (99, .01)), k.get(n, (99, 1))[0], time.time()
def together(paths):
    out = [None] * len(paths); ts = [threading.Thread(target=lambda i=i: out.__setitem__(i, get(paths[i]))) for i in range(len(paths))]; [t.start() for t in ts]; [t.join() for t in ts]; return out
no = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
song = lambda a, t, al="Album", art="x": {"artistName": a, "trackName": t, "collectionName": al, "artworkUrl100": f"https://is1-ssl.mzstatic.com/{art}/100x100bb.jpg", "previewUrl": "https://audio-ssl.itunes.apple.com/p.m4a"}
room(); net({"dzcdn": JPG}); s, h, b = get(P("aa")); ck("a cover comes through", s == 200 and b == JPG and h["Content-Type"] == "image/jpeg", (s, h))
for n in (56, 120, 250, 500, 1000): get(P("aa", n))
ck("one picture does for every size", len(calls) == 1, calls)
calls.clear(); together([P("bb")] * 6); ck("the same one asked for six times is fetched once", len(calls) == 1, calls)
# not here yet
lag["dzcdn"] = 1.6; t0 = time.time(); s, h, b = get(P("late", more="&soon=1")); ck("not here yet: says so at once", s == 503 and b"soon" in b and time.time() - t0 < 1.3 and h["Cache-Control"] == "no-store", (s, time.time() - t0))
time.sleep(1.2); s, h, b = get(P("late", more="&soon=1")); ck("and it came meanwhile", s == 200); lag.clear()
# whoever has room
room(deezer=(3, 99), apple=(4, 99), archive=(9, .01)); calls.clear()
for i in range(12): S.name_cover(u(f"m{i}"), f"Band {i}", f"Tune {i}", f"Record {i}")
def apple(url):
    i = re.search(r"Band\+(\d+)", url)[1]; return {"results": [song(f"Band {i}", f"Tune {i}", "Greatest Hits", "wrong"), song("Someone", f"Tune {i}"), song(f"Band {i}", f"Tune {i}", f"Record {i}", f"right{i}")]}
def brainz(url):
    i = re.search(r"Band\+(\d+)", url)[1]; return {"recordings": [{"title": f"Tune {i}", "artist-credit": [{"name": f"Band {i}"}], "releases": [{"id": f"r{i}", "title": f"Record {i}", "status": "Official"}]}]}
import re
got = {"dzcdn": JPG, "itunes.apple": apple, "mzstatic": JPG + b"2", "musicbrainz": brainz, "coverartarchive": JPG + b"3"}; net(got)
out = together([P(f"m{i}") for i in range(12)]); by = lambda k: sum(k in c for c in calls)
ck("three catalogues at once, each within its room", all(o[0] == 200 for o in out) and (by("dzcdn"), by("itunes.apple"), by("coverart")) == (3, 4, 5), (by("dzcdn"), by("itunes.apple"), by("coverart")))
ck("the same record, not a best-of or someone else's", all("/right" in c for c in calls if "mzstatic" in c), [c for c in calls if "mzstatic" in c])
# as it was on the PC: Deezer gives four and then nothing, and Apple takes a second
room(deezer=(3, 6), apple=(16, 3), archive=(2, 1.3)); gave = []; calls.clear(); lag.update({"itunes.apple": .8, "mzstatic": .25, "musicbrainz": .6, "coverartarchive": 1, "dzcdn": .1})
for i in range(18): S.name_cover(u(f"w{i}"), f"Band {i}", f"Tune {i}", f"Record {i}")
net(dict(got, dzcdn=lambda url: (gave.append(1), JPG if len(gave) < 5 else no)[1])); t0 = time.time(); out = together([P(f"w{i}") for i in range(18)]); took = time.time() - t0
ck(f"a wall of 18, with Deezer refusing: {took:.1f} seconds (about 30 before)", took < 6 and all(o[0] == 200 for o in out), took); lag.clear()
room(); net(dict(got, dzcdn=no)); calls.clear(); get(P("m99")); get(P("m98")); ck("a site that says no is left alone", by("dzcdn") == 1, calls)
s, h, b = get(P("nobody")); ck("none anywhere: says so, never sends the window knocking", s == 404 and "Location" not in h and h["Cache-Control"] == "no-store", (s, h))
S._img["until"].clear(); a = time.time(); get(P("ff")); ck("a second no is a longer rest", S._img["until"]["cdn-images.dzcdn.net"] - a > 1100)
S.name_cover(u("m90"), "Band 90", "Tune 90", "Record 90"); S.ROOM["apple"].left = 5; net(dict(got, **{"itunes.apple": no})); s, h, b = get(P("m90")); ck("Apple says no: the archive has it, and Apple rests", s == 200 and b.endswith(b"3") and S.ROOM["apple"].spare() < 1, s)
room(); S._img["until"].clear(); net(got); S.name_cover(u("m91"), "Band 91", "Tune 91"); S.cover_ahead(u("m91")); time.sleep(.3); calls.clear(); s, h, b = get(P("m91", more="&soon=1")); ck("fetched ahead: there when the page asks", s == 200 and not calls, (s, calls))
apple = {"results": [song("Mazzy Star", "Fade Into You")]}
for u in ("https://evil.example/a.jpg", "http://cdn-images.dzcdn.net/a.jpg", "https://cdn-images.dzcdn.net/a\r\nX: 1", "https://evil.example/?.dzcdn.net", ""):
    s, h, b = get("/api/img?u=" + urllib.parse.quote(u, safe="")); ck(f"never sends anyone elsewhere: {u!r}", s == 404 and "Location" not in h, (s, h))
class D:
    rows = []
    def _fetch(self, u): return {"data": self.rows if "artist%3A" in u else []}
S.dz = lambda: D()
D.rows = [dict(title="Fade Into You (Live)", preview="live", artist=dict(name="Mazzy Star")), dict(title="Fade Into You", preview="cover", artist=dict(name="Someone")), dict(title="Fade Into You", preview="right", artist=dict(name="Mazzy Star"))]
S.preview_sound_real = S.preview_sound
P2 = "/api/preview?artist=Mazzy+Star&title=Fade+Into+You+-+Remastered"; MP3 = b"\xff\xfb" + b"s" * 3000
for t_ in D.rows: t_["preview"] = f"https://cdnt-preview.dzcdn.net/{t_['preview']}.mp3"
net({"right.mp3": MP3}); s, h, b = get(P2); ck("a preview of the right song, through the app", s == 200 and b == MP3 and h["Content-Type"] == "audio/mpeg", (s, b[:80]))
net({"right.mp3": no, "/search?": apple, "p.m4a": b"\0\0\0\x1cftyp" + MP3}); s, h, b = get(P2); ck("or Apple's, when it won't play", s == 200 and h["Content-Type"] == "audio/mp4", (s, b[:80]))
net({"x.mp3": MP3}); s, h, b = get("/api/preview?u=" + urllib.parse.quote("https://cdnt-preview.dzcdn.net/x.mp3", safe="")); ck("one by its address", s == 200)
s, h, b = get("/api/preview?u=" + urllib.parse.quote("https://evil.example/x.mp3", safe="")); ck("only from the preview sites", s == 400, s)
net({"itunes": {"results": []}}); D.rows = []; s, h, b = get("/api/preview?artist=X&title=Y"); ck("none says so", s == 400 and b"no preview" in b, b)
srv.shutdown(); print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
