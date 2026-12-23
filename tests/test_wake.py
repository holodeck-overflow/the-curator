"""python3 tests/test_wake.py  (an iPhone puts the app to sleep and closes its connections: the curator opens them again)"""
import os, sys, tempfile, threading, time, urllib.request
os.environ.update(CURATOR_DATA=tempfile.mkdtemp(prefix="curator-wake-"), HOME=tempfile.mkdtemp(), CURATOR_APP="1", CURATOR_PORT="18931", CURATOR_IOS="1", CURATOR_ANDROID="1", CURATOR_SHELL="2", CURATOR_DEVICE="Mum’s iPhone", CURATOR_MUSIC=tempfile.mkdtemp())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S, sync
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m); ok or bad.append(n)
def up():
    try:
        with urllib.request.urlopen("http://127.0.0.1:18931/api/version", timeout=2) as r: return r.status == 200
    except OSError: return False
threading.Thread(target=S.open_server().serve_forever, daemon=True).start(); time.sleep(.3)
ck("answering", up()); ck("awake: nothing to do", S.listen_again() is False)
S.SERVING[0].socket.close(); time.sleep(.8); ck("asleep: connections closed", not up())
ck("back: open again", S.listen_again() is True and up()); ck("and once is enough", S.listen_again() is False and len(S.SERVING) == 1)
ck("known by its own name", sync.default_name(True) == "Mum’s iPhone"); ck("new code waits for the next start", S.phone_update_status()["canRestart"] is False)
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); os._exit(bool(bad))
