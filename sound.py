"""Listening to the songs themselves (step 3 of hand-curation): what they sound like, not only what they're tagged.

Two levels, both optional and set up from Settings → Listening:
  - librosa (about 250 MB): tempo, key, energy, brightness, dynamics and a timbre fingerprint, for every song in
    your library, measured quietly when nothing is playing.
  - CLAP, laion/larger_clap_general (about 2 GB with PyTorch): one vector for sound and for words, so songs can be
    compared by how they actually sound, and your own words ("really dreamy") matched against the audio.

When a signal is generated, the 30-second previews of its candidates are listened to as well, and the ones that
sound like the songs you love are leaned towards. The heavy libraries run in their own process (sound_worker.py),
so The Curator itself stays light; on a phone nothing runs, but what the PC measured arrives through Wi-Fi sync.
"""
import hashlib
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from net import urlopen as net_open
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "laion/larger_clap_general"
OLD_MODELS = ("laion/larger_clap_music",)      # its published weights are untrained: what it "heard" means nothing
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GET_PIP = "https://bootstrap.pypa.io/get-pip.py"


def cosine(a, b):
    if not a or not b or len(a) != len(b):
        return None
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else None


def mean(vs):
    vs = [v for v in vs if v]
    if not vs:
        return None
    n = len(vs[0])
    vs = [v for v in vs if len(v) == n]
    return [sum(v[i] for v in vs) / len(vs) for i in range(n)]


class Ears:
    def __init__(self, data_dir, ffmpeg, android, ua="TheCurator"):
        self.dir = Path(data_dir)
        self.lib = self.dir / "soundlib"
        self.pipdir = self.dir / "pip"
        self.store_path = self.dir / "sound.json"
        self.ffmpeg, self.android, self.ua = ffmpeg, android, ua
        self.lock = threading.Lock()
        self.proc = None
        self.last_use = 0.0
        self.job = {"running": False, "step": "", "error": "", "done": False}
        self.state = {"librosa": None, "clap": None}
        self.paused = False
        self.analysed_now = ""
        self.todo = 0
        try:
            self.store = json.loads(self.store_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.store = {}
        for k in [k for k, v in self.store.items() if v.get("error")]:
            del self.store[k]                      # a song that couldn't be listened to gets another try each start
        for k in [k for k, v in self.store.items() if v.get("clap") and v.get("by") != MODEL]:
            if k.startswith("tx:"):                # heard by another model: not comparable, so listened to again
                del self.store[k]
            else:
                self.store[k]["clap"] = None
        self._dirty = 0
        self.clap_error = ""                       # why deep listening isn't working, if it isn't
        self.last_error = ""
        self.clap_fails = 0

    # ----- what's here
    def save(self, force=False):
        self._dirty += 1
        if force or self._dirty >= 10:
            self._dirty = 0
            tmp = self.store_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.store), encoding="utf-8")
            os.replace(tmp, self.store_path)

    def installed(self):
        """Is librosa there (in the curator's own folder, or this Python), and CLAP?"""
        if self.android:
            return False
        if self.state["librosa"] is None:
            r = self.ask({"cmd": "ping", "clap": False}, start_only_if_ready=False)
            self.state["librosa"] = bool(r and r.get("ok"))
        return self.state["librosa"]

    def deep(self):
        if not self.installed():
            return False
        if self.state["clap"] is None:
            self.state["clap"] = any((self.lib / n).is_dir() for n in ("torch",)) and any((self.lib / n).is_dir() for n in ("transformers",))
        return self.state["clap"]

    def status(self):
        songs = sum(1 for k in self.store if not k.startswith("pv:"))
        return {"available": not self.android, "librosa": bool(self.installed()) if not self.android else False,
                "clap": bool(self.deep()) if not self.android else False, "songs": songs,
                "withClap": sum(1 for k, v in self.store.items() if not k.startswith("pv:") and v.get("clap")),
                "job": dict(self.job), "paused": self.paused, "now": self.analysed_now,
                "clapError": self.clap_error, "todo": self.todo}

    # ----- the worker process
    def _start(self):
        py = sys.executable
        self.proc = subprocess.Popen([py, "-I", str(HERE / "sound_worker.py"), str(self.lib), self.ffmpeg() or "ffmpeg"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     encoding="utf-8", creationflags=NO_WINDOW, cwd=str(self.dir))

    def ask(self, req, start_only_if_ready=True, timeout=180):
        if self.android:
            return None
        with self.lock:
            try:
                if not self.proc or self.proc.poll() is not None:
                    self._start()
                self.proc.stdin.write(json.dumps(req) + "\n")
                self.proc.stdin.flush()
                out = [None]

                def read():
                    out[0] = self.proc.stdout.readline()
                t = threading.Thread(target=read, daemon=True)
                t.start()
                t.join(timeout)
                if t.is_alive():
                    self.proc.kill()
                    self.proc = None
                    return {"error": "The listener took too long."}
                self.last_use = time.time()
                return json.loads(out[0]) if out[0] else None
            except Exception as e:
                self.proc = None
                return {"error": str(e)}

    def idle_stop(self):
        """The listener (and its model) leaves memory a few minutes after its last song."""
        while True:
            time.sleep(60)
            if self.proc and time.time() - self.last_use > 300:
                with self.lock:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
                    self.proc = None

    # ----- setting up: pip into the curator's own folder (works with Python's embeddable build too)
    def _pip(self, *args):
        py = sys.executable
        try:
            ok = subprocess.run([py, "-m", "pip", "--version"], capture_output=True, timeout=60, creationflags=NO_WINDOW).returncode == 0
        except Exception:
            ok = False
        if ok:
            cmd = [py, "-m", "pip"]
        else:
            if not (self.pipdir / "pip").is_dir():
                self.job["step"] = "Getting pip, the Python installer"
                self.pipdir.mkdir(parents=True, exist_ok=True)
                gp = self.pipdir / "get-pip.py"
                req = urllib.request.Request(GET_PIP, headers={"User-Agent": self.ua})
                with net_open(req, timeout=60) as r:
                    gp.write_bytes(r.read())
                subprocess.run([py, str(gp), "--target", str(self.pipdir), "--no-warn-script-location"], check=True,
                               capture_output=True, timeout=600, creationflags=NO_WINDOW)
            cmd = [py, "-c", f"import sys; sys.path.insert(0, r'{self.pipdir}'); from pip._internal.cli.main import main; sys.exit(main())"]
        r = subprocess.run(cmd + ["install", "--target", str(self.lib), "--upgrade", "--no-warn-script-location",
                                  "--disable-pip-version-check", *args], capture_output=True, text=True, timeout=3600,
                           creationflags=NO_WINDOW)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1][:200] if (r.stderr or r.stdout) else "pip failed")

    def setup(self, deep=False):
        if self.android:
            raise ValueError("On the phone, what your PC hears arrives through Wi-Fi sync.")
        if self.job["running"]:
            return self.status()

        def run():
            self.job.update(running=True, error="", done=False)
            try:
                self.lib.mkdir(parents=True, exist_ok=True)
                fix = deep and self.deep()         # the libraries are here: only check them again
                if fix:
                    if not self.checked() and shutil.disk_usage(self.dir).free < 1.5e9:
                        raise RuntimeError("the listening model needs about 1.5 GB free on this drive, and there's less than that")
                elif deep and shutil.disk_usage(self.dir).free < 4e9:
                    raise RuntimeError("deep listening needs about 4 GB free on this drive while it installs, and there's less than that")
                if not fix and (not self.installed() or not deep):
                    self.job["step"] = "Installing librosa (about 250 MB)"
                    self._pip("librosa")
                if deep and not fix:
                    self.job["step"] = "Installing PyTorch and CLAP (about 1 GB)"
                    extra = [] if os.name == "nt" else ["--extra-index-url", "https://download.pytorch.org/whl/cpu"]
                    self._pip("torch", "transformers", *extra)
                with self.lock:
                    if self.proc:
                        self.proc.kill()
                    self.proc = None
                self.state = {"librosa": None, "clap": None}
                r = self.ask({"cmd": "ping", "clap": False}, timeout=600)
                if not r or not r.get("ok"):
                    raise RuntimeError((r or {}).get("error") or "The listener didn't start.")
                if deep:
                    self.job["step"] = "Checking deep listening" if self.checked() else "Downloading the listening model (about 800 MB)"
                    self._check_model()
                self.job.update(done=True, step="")
            except Exception as e:
                self.job["error"] = f"Couldn't set up listening: {e}"
            finally:
                self.job["running"] = False
        threading.Thread(target=run, daemon=True).start()
        return dict(self.status(), job=dict(self.job, running=True))

    # ----- listening
    def checked(self):
        """Has this model been downloaded and shown to tell sounds apart?"""
        try:
            return (self.lib / "clap-checked.txt").read_text(encoding="utf-8").strip() == MODEL
        except OSError:
            return False

    def use_deep(self):
        return bool(self.deep() and not self.clap_error and self.checked())

    def _check_model(self):
        """Download the model if it isn't here and try it out, in a process of its own so that listening isn't
        held up meanwhile. Models it replaces are cleared away afterwards."""
        r = subprocess.run([sys.executable, "-I", str(HERE / "sound_worker.py"), str(self.lib), self.ffmpeg() or "ffmpeg", "check"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200,
                           creationflags=NO_WINDOW, cwd=str(self.dir))
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            out = {"clap_error": (r.stderr.strip().splitlines() or ["it didn't start"])[-1][:200]}
        if not out.get("clap"):
            self.clap_error = out.get("clap_error") or "it didn't start"
            raise RuntimeError(f"CLAP didn't work ({self.clap_error}). Listening carries on with librosa alone.")
        (self.lib / "clap-checked.txt").write_text(MODEL, encoding="utf-8")
        for old in OLD_MODELS:
            shutil.rmtree(self.lib / "hf" / "hub" / ("models--" + old.replace("/", "--")), ignore_errors=True)
        self.clap_error, self.clap_fails = "", 0

    def _heard(self, r):
        """Remember what went wrong, if anything did: CLAP failing is not the same as listening failing."""
        if r and r.get("clap"):
            self.clap_fails = 0
        elif r and r.get("clap_error"):
            self.clap_fails += 1
            if self.clap_fails >= 3:               # one odd song is nothing; three in a row and it isn't working
                self.clap_error = r["clap_error"]
                print("Deep listening:", self.clap_error)
        self.last_error = (r or {}).get("error") or ("" if r else "The listener didn't answer.")

    def analyse_file(self, vid, path):
        r = self.ask({"cmd": "audio", "path": str(path), "clap": self.use_deep()})
        self._heard(r)
        if r and r.get("feat"):
            self.store[vid] = {"feat": r["feat"], "vec": r["vec"], "clap": r.get("clap"), "by": MODEL, "at": int(time.time())}
            self.save()
            return self.store[vid]
        if r and r.get("error") and not self.store.get(vid, {}).get("feat"):     # never over a good measurement
            self.store[vid] = {"error": r["error"][:120], "at": int(time.time())}
            self.save()
        return None

    def analyse_preview(self, key, url):
        k = "pv:" + key
        if k in self.store and (self.store[k].get("clap") or not self.use_deep()):
            return self.store[k]
        r = self.ask({"cmd": "audio", "url": url, "clap": self.use_deep()}, timeout=90)
        self._heard(r)
        if r and r.get("feat"):
            self.store[k] = {"vec": r["vec"], "clap": r.get("clap"), "by": MODEL, "feat": r["feat"]}
            self.save()
            return self.store[k]
        return self.store.get(k)

    def text(self, words):
        k = "tx:" + hashlib.sha1(" ".join(words).encode()).hexdigest()[:12]
        if k in self.store:
            return self.store[k].get("clap")
        if not self.use_deep():
            return None
        r = self.ask({"cmd": "text", "words": words})
        self._heard(r)
        v = (r or {}).get("clap")
        if v:
            self.store[k] = {"clap": v, "by": MODEL}
            self.save()
        return v

    def library_pass(self, local_files, local_path, quiet):
        """In the background: every downloaded song gets listened to once, never while music is playing."""
        time.sleep(90)
        while True:
            try:
                if self.paused or self.android or not self.installed():
                    time.sleep(120)
                    continue
                if self.deep() and not self.checked() and not self.job["running"] and not self.job["error"]:
                    self.setup(deep=True)          # deep listening is wanted, but this model isn't here yet
                todo = [(vid, url) for vid, url in local_files().items() if vid not in self.store
                        or (self.use_deep() and not self.store[vid].get("clap") and not self.store[vid].get("error"))]
                self.todo = len(todo)
                if not todo:
                    self.analysed_now = ""
                    self.save(force=True)
                    for _ in range(20):            # look again in ten minutes, or as soon as deep listening is ready
                        ready = self.use_deep()
                        time.sleep(30)
                        if self.use_deep() and not ready:
                            break
                    continue
                for vid, url in todo[:20]:
                    while not quiet():
                        time.sleep(20)
                    p = local_path(url)
                    if p and p.is_file():
                        self.analysed_now = p.stem[:80]
                        self.analyse_file(vid, p)
                    self.todo = max(0, self.todo - 1)
                self.save(force=True)
            except Exception as e:
                print("Listening:", e)
                time.sleep(300)

    # ----- what the engine asks
    def sound_of(self, vid):
        s = self.store.get(vid) or {}
        return s if s.get("feat") else None

    def profile(self, ids):
        """What the songs you love sound like, on average."""
        have = [self.store[i] for i in ids if self.store.get(i, {}).get("feat")]
        if not have:
            return None
        return {"vec": mean([h["vec"] for h in have]), "clap": mean([h.get("clap") for h in have]), "n": len(have)}

    def alike(self, vid=None, vec=None, ids=(), n=24):
        """The library's songs closest to one song (vid) or to words (vec, a CLAP text vector): [(id, how close)].
        Closeness is by CLAP where both have it, else by librosa's measurements."""
        me = self.store.get(vid) or {} if vid else {}
        want = vec or me.get("clap")
        out = []
        if want:
            out = [(i, cosine(want, self.store[i]["clap"])) for i in ids if i != vid and self.store.get(i, {}).get("clap")]
        if len(out) < 4 and me.get("vec"):
            have = [i for i in ids if self.store.get(i, {}).get("vec")]
            if len(have) > 3:                      # each measurement on the same footing before comparing
                cols = list(zip(*[self.store[i]["vec"] for i in have]))
                mu = [sum(c) / len(c) for c in cols]
                sd = [math.sqrt(sum((x - m) ** 2 for x in c) / len(c)) or 1 for c, m in zip(cols, mu)]
                z = lambda v: [(x - m) / s for x, m, s in zip(v, mu, sd)]
                mine = z(me["vec"])
                out = [(i, cosine(mine, z(self.store[i]["vec"]))) for i in have if i != vid]
        return sorted([(i, round(c, 4)) for i, c in out if c is not None], key=lambda x: -x[1])[:n]

    def score(self, cands, profile, words=None, progress=None, limit=48, word_share=.3, seconds=45):
        """c["sound"] in -1..1 for candidates with a preview: how much more (or less) they sound like your
        favourites than the other candidates do. Returns how many were listened to."""
        wvec = self.text(words) if words else None
        if not profile and not wvec:
            return 0
        heard = []
        rings, todo = {}, []                       # some from every distance, not just the closest
        for c in cands:
            if c.get("preview"):
                rings.setdefault(c.get("ring"), []).append(c)
        for turn in itertools.zip_longest(*rings.values()):
            todo += [c for c in turn if c]
        todo = sorted(todo, key=lambda c: c.get("likely", 999))[:limit]
        began = time.time()
        for i, c in enumerate(todo):
            if time.time() - began > seconds and len(heard) >= 6:      # enough to compare; the slowest PCs shouldn't wait on the rest
                break
            if progress:
                progress("Listening to the candidates", i + 1, len(todo))
            s = self.analyse_preview(str(c.get("dzid") or hashlib.sha1(c["preview"].encode()).hexdigest()[:16]), c["preview"])
            if not s:
                continue
            heard.append((c, s))
        self.save(force=True)
        if len(heard) < 4:
            return len(heard)

        def spread(vals):                          # how far above or below the rest each one is
            mu = sum(vals) / len(vals)
            sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals)) or 1
            return [(v - mu) / (2 * sd) for v in vals]
        # one yardstick for all of them (CLAP's and librosa's scales differ): CLAP if nearly every one has it
        total, deep = len(heard), [(c, s) for c, s in heard if s.get("clap")]
        by_clap = len(deep) >= max(4, .7 * total) and (wvec or (profile or {}).get("clap"))
        if by_clap:
            heard = deep
        if not profile:
            if not by_clap:
                return 0
            sims, word_share = [0.0] * len(heard), 1
        else:
            k = "clap" if by_clap and profile.get("clap") else "vec"
            sims = spread([cosine(s[k], profile[k]) or 0 for _, s in heard])
        if wvec and by_clap:                       # your words, against the sound itself
            ws = spread([cosine(s["clap"], wvec) or 0 for _, s in heard])
            sims = [(1 - word_share) * a + word_share * b for a, b in zip(sims, ws)]
            for (c, _), w in zip(heard, ws):
                c["sound_words"] = max(-1.0, min(1.0, w))
        for (c, s), v in zip(heard, sims):
            c["sound"] = max(-1.0, min(1.0, v))
            c["sound_feat"] = s.get("feat")
        return total

    # ----- Wi-Fi sync: what one device heard, the other gets
    def ids(self):
        """What's been measured; "|c" marks the ones heard deeply, so those are passed on when they're new."""
        return [k + ("|c" if v.get("clap") else "") for k, v in self.store.items() if not k.startswith(("pv:", "tx:")) and v.get("feat")]

    def get(self, ids):
        ids = {str(i).removesuffix("|c") for i in ids}
        return {i: self.store[i] for i in ids if i in self.store}

    def put(self, entries):
        n = 0
        for k, v in (entries or {}).items():
            if isinstance(v, dict) and v.get("clap") and v.get("by") != MODEL:
                v = dict(v, clap=None)             # from a device still using another model
            if isinstance(v, dict) and v.get("feat") and (k not in self.store or (v.get("clap") and not self.store[k].get("clap"))):
                self.store[k] = v
                n += 1
        if n:
            self.save(force=True)
        return n
