"""python3 tests/test_launch.py  (starting: slow, broken, already there, and gone when the window is)"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, textwrap, threading, time, types, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
bad = []
def ck(n, ok, m=""):
    print("ok   " if ok else "FAIL ", n, "" if ok else m, flush=True); ok or bad.append(n)
def get(p, t=3):
    with urllib.request.urlopen(f"http://127.0.0.1:8778{p}", timeout=t) as r: return r.read()
def up():
    try: return bool(json.loads(get("/api/version", 1)).get("version"))
    except Exception: return False
def wait(f, s):
    e = time.time() + s
    while time.time() < e:
        if f(): return True
        time.sleep(.1)
    return False
if up(): sys.exit("Something is already on port 8778.")
home = Path(tempfile.mkdtemp(prefix="curator-launch-"))
for f in list(ROOT.glob("*.py")) + [ROOT / "curator.html"]: shutil.copy(f, home)
(home / "app").mkdir(); shutil.copy(ROOT / "app" / "launcher.py", home / "app")
os.environ.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "roaming"), CURATOR_DATA=str(home / "data")); (home / "data").mkdir()
real = (home / "server.py").read_text(encoding="utf-8")
slow = lambda s: (home / "server.py").write_text(real.replace("    activate()\n    keep_backup(\"at start\"", f"    time.sleep({s})\n    activate()\n    keep_backup(\"at start\"", 1), encoding="utf-8")
def launcher():
    spec = importlib.util.spec_from_file_location("launcher_t", home / "app" / "launcher.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.python_cmd = lambda: [sys.executable]; return m
class Ev:
    def __iadd__(s, f): return s
class Win:
    def __init__(s, title, url=None, html=None, **k): s.seen = [url or html]; s.k = k; s.events = types.SimpleNamespace(shown=Ev(), closed=Ev())
    def load_url(s, u): s.seen.append(u)
    def load_html(s, h): s.seen.append(h)
def run(m, act=lambda w: None):
    w = []
    def create(*a, **k): w.append(Win(*a, **k)); return w[0]
    def start(func=None, **k):
        if func: func()
        act(w[0])
    sys.modules["webview"] = types.SimpleNamespace(create_window=create, start=start); t = time.time(); m.main(); return w[0], time.time() - t
# 1. start-up work that takes long: the window has its page at once, and the data as soon as it's ready
slow(5); m = launcher(); got = {}
def look(w):
    t = time.time(); got["page"] = b"<title>" in get("/curator.html"); got["page_s"] = time.time() - t; got["api"] = json.loads(get("/api/profiles", 30)) if True else 0; got["api_s"] = time.time() - t
w, _ = run(m, look); ck("slow start: the page straight away", w.seen == [m.URL] and got["page"] and got["page_s"] < 2, (w.seen, got)); ck("its data when it's ready, not an error", 1.5 < got["api_s"] < 15, got)
ck("closing the window stops it", wait(lambda: not up(), 8))
# 2. so slow that it doesn't even answer: says so, then goes on to the page by itself
(home / "server.py").write_text("import time\ntime.sleep(11)\n" + real, encoding="utf-8"); m = launcher(); w, s = run(m)
ck("very slow: says it's starting, then opens", "Starting the Curator" in w.seen[0] and w.seen[-1] == m.URL and w.k["easy_drag"] is False, (w.seen, s)); ck("noted in the log", "slow start" in (m.LOGS / "launcher.log").read_text(encoding="utf-8")); wait(lambda: not up(), 8)
# 3. broken: says so quickly, and why
(home / "server.py").write_text("raise SystemExit(1)\n", encoding="utf-8"); m = launcher(); m.shutil.disk_usage = lambda p: types.SimpleNamespace(free=2.6e9); w, s = run(m)
ck("broken: a clear message, soon", "couldn't start" in w.seen[-1] and "2.6 GB free" in w.seen[-1] and "server.log" in w.seen[-1] and s < 12, (w.seen, s)); time.sleep(2.5)
# 4. the window crashes: nothing is left running
(home / "server.py").write_text(real, encoding="utf-8")
code = textwrap.dedent(f"""
    import importlib.util, sys, time
    s = importlib.util.spec_from_file_location('l', {str(home / 'app' / 'launcher.py')!r}); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); m.python_cmd = lambda: [sys.executable]
    print(m.Server().start(60), flush=True); time.sleep(600)""")
p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True); ck("starts for real", p.stdout.readline().strip() == "True" and up()); p.kill(); p.wait()
if os.name == "nt": ck("the window crashed: the server goes too", wait(lambda: not up(), 25))
else: subprocess.run(["pkill", "-f", str(home / "server.py")]); print("skip  a crashed window (Windows only)")
# 4b. out of memory for a moment while a request comes in: that one may fail, the next is answered
deaf = textwrap.dedent(f"""
    import sys, threading, urllib.request; sys.path.insert(0, {str(home)!r}); import server
    s = server.open_server(); go = threading.Thread(target=s.serve_forever, daemon=True); go.start()
    real = threading.Thread._bootstrap
    def broke(self): raise MemoryError
    threading.Thread._bootstrap = broke
    server.answering(2); threading.Thread._bootstrap = real
    print('answers', server.answering(3))""")
r = subprocess.run([sys.executable, "-c", deaf], capture_output=True, text=True, timeout=60); ck("short of memory for a moment: still answers after", "answers True" in r.stdout, (r.stdout, r.stderr[-600:]))
# 4c. a second copy leaves the first alone
env = dict(os.environ, CURATOR_APP="1"); one = subprocess.Popen([sys.executable, str(home / "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); ck("one copy", wait(up, 30))
two = subprocess.run([sys.executable, str(home / "server.py")], env=env, capture_output=True, text=True, timeout=60); ck("a second one stands aside", two.returncode == 0 and "already running" in two.stdout and up() and one.poll() is None, (two.returncode, two.stdout, two.stderr[-400:])); one.kill(); one.wait(); wait(lambda: not up(), 8)
# 4d. a copy from before that holds the port and answers nothing, bound the way versions up to .24.4 did it
stuck = home / "old"; stuck.mkdir(); (stuck / "server.py").write_text("import socket, time\ns = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('127.0.0.1', 8778)); s.listen(64); print('held', flush=True); time.sleep(600)\n", encoding="utf-8")
p = subprocess.Popen([sys.executable, str(stuck / "server.py")], stdout=subprocess.PIPE, text=True); p.stdout.readline()
if os.name == "nt":
    m = launcher(); w, s = run(m, lambda w: got.update(cleared=up())); ck("a stuck copy is cleared, and it opens", w.seen[-1] == m.URL and got["cleared"] and p.poll() is not None, (w.seen[-1][:300], s, (home / "app/logs/server.log").read_text(errors="replace")[-600:])); print("     took", round(s), "s")
    # and something that isn't the Curator is never touched
    wait(lambda: not up(), 8); (stuck / "other.py").write_text((stuck / "server.py").read_text()); p2 = subprocess.Popen([sys.executable, str(stuck / "other.py")], stdout=subprocess.PIPE, text=True); p2.stdout.readline()
    r = subprocess.run([sys.executable, str(home / "server.py")], env=env, capture_output=True, text=True, timeout=120); ck("another program on the port is left alone", r.returncode == 1 and p2.poll() is None and "taken by something else" in r.stdout, (r.returncode, r.stdout, r.stderr[-300:])); p2.kill(); p2.wait()
else: print("skip  a stuck copy (Windows only)")
p.kill(); p.wait(); time.sleep(1)
# 5. the real window, on Windows: opened by a slow start, it ends up on the page, and the page asks for its data
sys.modules.pop("webview", None)
if os.name == "nt" and importlib.util.find_spec("webview"):
    asked = home / "asked.txt"
    (home / "server.py").write_text("import time\ntime.sleep(12)\n" + real.replace("    def ours(self):", f"    def ours(self):\n        open({str(asked)!r}, 'a').write(self.path + chr(10))\n        return self.ours_()\n\n    def ours_(self):", 1), encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(home / "app" / "launcher.py")]); seen = lambda: asked.read_text() if asked.exists() else ""
    ck("a real window goes from Starting to the page", wait(lambda: "/curator.html" in seen() and "/api/signals" in seen(), 90), (seen()[:300], (home / "app/logs/launcher.log").read_text()[-600:]))
    log = (home / "app/logs/launcher.log").read_text(encoding="utf-8"); ck("and says why it was slow", "slow start" in log and "using Edge" not in log, log[-800:]); p.kill(); p.wait(); ck("and nothing is left behind", wait(lambda: not up(), 25))
else: print("skip  a real window (Windows with pywebview only)")
print("\nAll passed" if not bad else f"\n{len(bad)} failed"); sys.exit(bool(bad))
