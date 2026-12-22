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
U = "https://cdn-images.dzcdn.net/images/cover/ab/500x500-000000-80-0-0.jpg"; P = "/api/img?u=" + urllib.parse.quote(U, safe="")
calls = []
def net(answer):
    def f(req, timeout=15):
        calls.append(req.full_url)
        if isinstance(answer, Exception): raise answer
        r = io.BytesIO(answer); r.headers = {"Content-Type": "text/html"}; return r
    S.net_open = f
for why, answer in (("refused", urllib.error.HTTPError(U, 403, "Forbidden", {}, None)), ("offline", urllib.error.URLError("x")), ("a page, not a picture", b"<html>")):
    net(answer); s, h, b = get(P); ck(f"{why}: the window is sent to the picture itself", s == 302 and h["Location"] == U and h["Cache-Control"] == "no-store", (s, h))
net(b"\xff\xd8\xffpicture"); s, h, b = get(P); ck("a cover comes through", s == 200 and b.startswith(b"\xff\xd8\xff") and h["Content-Type"] == "image/jpeg", (s, h))
calls.clear(); net(urllib.error.URLError("offline")); s, h, b = get(P); ck("and is kept: no second fetch, and there offline", s == 200 and not calls, (s, calls))
for u in ("https://evil.example/a.jpg", "http://cdn-images.dzcdn.net/a.jpg", "https://cdn-images.dzcdn.net/a\r\nX: 1", "https://evil.example/?.dzcdn.net", ""):
    s, h, b = get("/api/img?u=" + urllib.parse.quote(u, safe="")); ck(f"never sends anyone elsewhere: {u!r}", s == 404 and "Location" not in h, (s, h))
class D:
    rows = []
    def _fetch(self, u): return {"data": self.rows if "artist%3A" in u else []}
S.dz = lambda: D()
D.rows = [dict(title="Fade Into You (Live)", preview="live", artist=dict(name="Mazzy Star")), dict(title="Fade Into You", preview="cover", artist=dict(name="Someone")), dict(title="Fade Into You", preview="right", artist=dict(name="Mazzy Star"))]
s, h, b = get("/api/preview?artist=Mazzy+Star&title=Fade+Into+You+-+Remastered"); ck("a preview of the right song", b'"right"' in b, b)
D.rows = []; s, h, b = get("/api/preview?artist=X&title=Y"); ck("none says so", s == 400 and b"no preview" in b, b)
srv.shutdown(); print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
