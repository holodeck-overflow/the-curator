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
S.IMG_PACE = .01; JPG = b"\xff\xd8\xffpicture"
u = lambda h, n=500: f"https://cdn-images.dzcdn.net/images/cover/{h}/{n}x{n}-000000-80-0-0.jpg"
P = lambda *a: "/api/img?u=" + urllib.parse.quote(u(*a), safe="")
calls = []
def net(answers):
    def f(req, timeout=15):
        url = req.full_url; calls.append(url)
        a = next(v for k, v in answers.items() if k in url)
        if isinstance(a, Exception): raise a
        r = io.BytesIO(a if isinstance(a, bytes) else json.dumps(a).encode()); r.headers = {}; return r
    S.net_open = f
no = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
net({"dzcdn": JPG}); s, h, b = get(P("aa")); ck("a cover comes through", s == 200 and b == JPG and h["Content-Type"] == "image/jpeg", (s, h))
for n in (56, 120, 250, 500): get(P("aa", n))
ck("one picture does for every small size", len(calls) == 1, calls)
calls.clear(); ts = [threading.Thread(target=get, args=(P("bb"),)) for _ in range(6)]; [t.start() for t in ts]; [t.join() for t in ts]
ck("the same one asked for six times is fetched once", len(calls) == 1, calls)
S.IMG_PACE = .1; t0 = time.time(); ts = [threading.Thread(target=get, args=(P(f"p{i}"),)) for i in range(12)]; [t.start() for t in ts]; [t.join() for t in ts]
ck("never in a burst", time.time() - t0 >= .65, time.time() - t0); S.IMG_PACE = .01
apple = {"results": [{"artistName": "Kraftwerk", "trackName": "The Model", "artworkUrl100": "https://is1-ssl.mzstatic.com/x/100x100bb.jpg", "previewUrl": "https://a/p.m4a"}]}
S.name_cover(u("cc", 1000), "Kraftwerk", "The Model"); S._art["itunes_last"] = 0
net({"dzcdn": no, "itunes": apple, "mzstatic": JPG + b"2"}); calls.clear(); s, h, b = get(P("cc"))
ck("turned away: the cover comes from Apple", s == 200 and b == JPG + b"2" and h["Cache-Control"] == "max-age=600", (s, h, calls))
get(P("dd")); get(P("ee")); ck("and Deezer is left alone", sum("dzcdn" in c for c in calls) == 1, calls)
calls.clear(); s, h, b = get(P("cc", 250)); ck("which is kept too", s == 200 and not calls, calls)
s, h, b = get(P("aa")); ck("what was fetched before still shows", s == 200 and b == JPG)
s, h, b = get(P("dd")); ck("none anywhere: says so, never sends the window knocking", s == 404 and "Location" not in h and h["Cache-Control"] == "no-store", (s, h))
S._img["until"].clear(); net({"dzcdn": JPG}); s, h, b = get(P("cc")); ck("after the rest, the real one", b == JPG and h["Cache-Control"] == "max-age=2592000", h)
net({"dzcdn": no, "itunes": {"results": []}, "musicbrainz": {}}); get(P("ff")); a = S._img["until"]["cdn-images.dzcdn.net"]; S._img["until"].clear(); get(P("gg"))
ck("a second no is a longer rest", S._img["until"]["cdn-images.dzcdn.net"] - a > 400)
s, h, b = get(P("aa", 1000)); ck("the small one stands in for the large", s == 200 and b == JPG)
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
apple["results"][0].update(artistName="Mazzy Star", trackName="Fade Into You", previewUrl="https://audio-ssl.itunes.apple.com/p.m4a"); S._art["itunes_last"] = 0
net({"right.mp3": no, "/search?": apple, "p.m4a": b"\0\0\0\x1cftyp" + MP3}); s, h, b = get(P2); ck("or Apple's, when it won't play", s == 200 and h["Content-Type"] == "audio/mp4", (s, b[:80]))
net({"x.mp3": MP3}); s, h, b = get("/api/preview?u=" + urllib.parse.quote("https://cdnt-preview.dzcdn.net/x.mp3", safe="")); ck("one by its address", s == 200)
s, h, b = get("/api/preview?u=" + urllib.parse.quote("https://evil.example/x.mp3", safe="")); ck("only from the preview sites", s == 400, s)
net({"itunes": {"results": []}}); D.rows = []; S._art["itunes_last"] = 0; s, h, b = get("/api/preview?artist=X&title=Y"); ck("none says so", s == 400 and b"no preview" in b, b)
srv.shutdown(); print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
