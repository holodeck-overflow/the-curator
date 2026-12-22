"""python3 tests/test_net.py  (no internet needed: a PC whose list of certificates is out of date still gets its pictures)"""
import io, os, ssl, sys, tempfile, urllib.error, urllib.request
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-net-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import net, server as S
calls = []
class R(io.BytesIO):
    headers = {"Content-Type": "image/jpeg"}
def old_pc(req, timeout=15, context=None):
    calls.append(context is not None)
    if context is None:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("certificate has expired"))
    return R(b"\xff\xd8\xffjpg")
urllib.request.urlopen = old_pc
data, kind = S.fetch_image("https://cdn-images.dzcdn.net/images/cover/x/500x500-000000-80-0-0.jpg")
ok = data[:3] == b"\xff\xd8\xff" and calls == [False, True]
print("ok   " if ok else "FAIL ", "pictures come through with the certificates the app brings", calls)
src = open(S.__file__, encoding="utf-8").read()
raw = [l for l in src.splitlines() if "urllib.request.urlopen(" in l and "127.0.0.1" not in l]
print("ok   " if not raw else "FAIL ", "nothing outside is opened without them", raw)
print("All passed" if ok and not raw else "failed"); sys.exit(not (ok and not raw))
