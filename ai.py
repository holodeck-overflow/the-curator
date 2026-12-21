"""The Curator's local AI: a language model running on this PC (no account, no internet once set up)
that does what a person curating by hand does, with the engine checking its work.

Runtime: llama.cpp's llama-server (the Vulkan build: NVIDIA, AMD and Intel graphics alike), started
only when a signal is being grown and stopped again after a few idle minutes, so the graphics card is
free for everything else. Models are open-weight GGUF files from Hugging Face.

How it grows a signal (the same steps as by hand):
  1. listen  - the model reads the profile (hearts, thumbs, kept lyric lines, comments, what's been
               played, skipped and turned up) and the seed, names the thread the listener responds to,
               and suggests songs from its own knowledge, from close to the seed out to far discoveries.
  2. check   - every suggestion is looked up in the music catalogue; songs that don't exist are dropped.
  3. choose  - the model picks the twelve from its checked ideas plus the engine's map of the
               neighbourhood, gives each a closeness from +1 to -1, and writes why it's there.
  4. enforce - the engine applies the rules (nothing already in the profile, one song per artist,
               a spread from close to far) and fills any gap.
"""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import zipfile

from net import urlopen
from pathlib import Path

PORT = 8779
from net import UA  # noqa: E402  (one name, with a contact, for every site)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IDLE_STOP = 600            # seconds without use before the model is unloaded

MODELS = {
    "tiny": {"name": "Qwen3.5 2B", "repo": "unsloth/Qwen3.5-2B-GGUF", "file": "Qwen3.5-2B-Q4_K_M.gguf",
             "gb": 1.3, "ram": 8, "ctx": 16384, "args": ["-ngl", "99"],
             "about": "Runs on almost any PC, even without a graphics card. Knows the least music: keep research on."},
    "small": {"name": "Qwen3.5 4B", "repo": "unsloth/Qwen3.5-4B-GGUF", "file": "Qwen3.5-4B-Q4_K_M.gguf",
              "gb": 2.7, "ram": 8, "ctx": 16384, "args": ["-ngl", "99"],
              "about": "Small and quick. Best with research on."},
    "gemma4": {"name": "Gemma 4 E4B", "repo": "unsloth/gemma-4-E4B-it-GGUF", "file": "gemma-4-E4B-it-Q4_K_M.gguf",
               "gb": 5.0, "ram": 12, "ctx": 16384, "args": ["-ngl", "99"],
               "about": "Small, with more general knowledge than most models its size."},
    "standard": {"name": "Qwen3.5 9B", "repo": "unsloth/Qwen3.5-9B-GGUF", "file": "Qwen3.5-9B-Q4_K_M.gguf",
                 "gb": 5.7, "ram": 12, "ctx": 16384, "args": ["-ngl", "99"],
                 "about": "The all-rounder for an 8 GB graphics card. Runs fully on the card."},
    "gemma12": {"name": "Gemma 4 12B", "repo": "unsloth/gemma-4-12b-it-GGUF", "file": "gemma-4-12b-it-IQ4_XS.gguf",
                "gb": 6.4, "ram": 16, "ctx": 8192, "args": ["-ngl", "99"],
                "about": "Knows more music than the 9B; just fits an 8 GB graphics card."},
    "large": {"name": "Qwen3.6 35B-A3B", "repo": "unsloth/Qwen3.6-35B-A3B-GGUF", "file": "Qwen3.6-35B-A3B-UD-IQ4_XS.gguf",
              "gb": 17.7, "ram": 32, "ctx": 16384, "args": ["-ngl", "99", "--n-cpu-moe", "28"],
              "about": "Much larger: knows far more music. Part of it runs from RAM."},
}


def ram_gb():
    """Installed RAM in GB (Windows), or 0 if unknown."""
    try:
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS(); m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return round(m.ullTotalPhys / 1024 ** 3)
    except Exception:
        try:
            return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3)
        except Exception:
            return 0


def tie_to_this_process(proc):
    """Windows: put the model's process in a job that closes with the curator, so it never lingers
    holding the graphics card's memory, even if the curator is killed. Returns the job handle (keep it)."""
    if os.name != "nt":
        return None
    try:
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]

        class Io(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

        class Ext(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("Io", Io), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
        job = k.CreateJobObjectW(None, None)
        info = Ext()
        info.Basic.LimitFlags = 0x2000                        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        k.AssignProcessToJobObject(job, ctypes.c_void_p(int(proc._handle)))
        return job
    except Exception:
        return None


def port_answers():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


class LocalAI:
    def __init__(self, home, settings_get, settings_set):
        self.home = Path(home)
        self.rt, self.models = self.home / "runtime", self.home / "models"
        self.get, self.set = settings_get, settings_set
        self.lock = threading.Lock()
        self.proc = None
        self.last_used = 0
        self.state = {"busy": False, "stage": "", "pct": 0, "error": ""}
        threading.Thread(target=self._idle_watch, daemon=True).start()

    # ---------------- what's installed
    def server_exe(self):
        hits = sorted(self.rt.rglob("llama-server.exe")) or sorted(self.rt.rglob("llama-server"))
        return hits[0] if hits else None

    def model_key(self):
        return self.get().get("ai_model", "standard")

    def model_path(self, key=None):
        return self.models / MODELS[key or self.model_key()]["file"]

    def ready(self, key=None):
        return bool(self.server_exe()) and self.model_path(key).is_file()

    def status(self):
        s = self.get()
        return dict(self.state, ready=self.ready(), enabled=bool(s.get("ai_enabled", True)) and self.ready(),
                    model=self.model_key(), running=bool(self.proc and self.proc.poll() is None), ram=ram_gb(),
                    models={k: {"name": m["name"], "gb": m["gb"], "ram": m["ram"], "about": m["about"],
                                "installed": self.model_path(k).is_file()} for k, m in MODELS.items()})

    # ---------------- setting up: the runtime and a model, downloaded with progress (and resumed if cut off)
    def setup(self, key):
        if key not in MODELS:
            raise ValueError("Unknown model.")
        with self.lock:
            if self.state["busy"]:
                raise ValueError("Already setting up.")
            self.state.update(busy=True, stage="Starting", pct=0, error="")
        threading.Thread(target=self._setup, args=(key,), daemon=True).start()
        return self.status()

    def _setup(self, key):
        try:
            if not self.server_exe():
                self._stage("Getting the AI runtime (llama.cpp)", 0)
                url = self._runtime_url()
                zpath = self.home / "runtime.zip"
                self._download(url, zpath, "Getting the AI runtime (llama.cpp)")
                self.rt.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(zpath) as z:
                    z.extractall(self.rt)
                zpath.unlink()
                if not self.server_exe():
                    raise RuntimeError("The runtime download didn't contain llama-server.")
            m = MODELS[key]
            if not self.model_path(key).is_file():
                url = f"https://huggingface.co/{m['repo']}/resolve/main/{m['file']}"
                self._download(url, self.model_path(key), f"Downloading {m['name']} ({m['gb']:.1f} GB)")
            self.stop()
            self.set(ai_model=key, ai_enabled=True)
            self._stage("Ready", 100)
        except Exception as e:
            with self.lock:
                self.state.update(error=f"Setup stopped: {e}")
        finally:
            with self.lock:
                self.state["busy"] = False

    def _stage(self, text, pct):
        with self.lock:
            self.state.update(stage=text, pct=pct)

    def _runtime_url(self):
        req = urllib.request.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8",
                                     headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
        with urlopen(req, timeout=30) as r:
            releases = json.loads(r.read().decode("utf-8"))
        for rel in releases:
            for a in rel.get("assets", []):
                if a["name"].endswith("-bin-win-vulkan-x64.zip"):
                    return a["browser_download_url"]
        raise RuntimeError("Couldn't find llama.cpp's Windows download.")

    def _download(self, url, dest, label):
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        have = part.stat().st_size if part.is_file() else 0
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={have}-"} if have else {})})
        with urlopen(req, timeout=60) as r:
            if have and r.status != 206:            # the server ignored the resume: start over
                have = 0
            total = have + int(r.headers.get("Content-Length") or 0)
            with open(part, "ab" if have else "wb") as f:
                done, tick = have, 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if time.time() - tick > .5:
                        tick = time.time()
                        self._stage(label, round(done / total * 100, 1) if total else 0)
        if total and part.stat().st_size < total:
            raise RuntimeError("The download was cut short. Press Set up again to carry on where it stopped.")
        part.replace(dest)

    def remove(self, key):
        self.stop()
        p = self.model_path(key)
        if p.is_file():
            p.unlink()
        return self.status()

    # ---------------- running the model
    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.last_used = time.time()
                return
            exe, m = self.server_exe(), MODELS[self.model_key()]
            if not exe or not self.model_path().is_file():
                raise RuntimeError("The local AI isn't set up yet.")
            if self.proc is None and port_answers():           # one left running by an earlier curator: use it
                self.last_used = time.time()
                return
            log = open(self.home / "llama-server.log", "a", encoding="utf-8")
            self.proc = subprocess.Popen([str(exe), "-m", str(self.model_path()), "--host", "127.0.0.1", "--port", str(PORT),
                                          "-c", str(m["ctx"]), "--jinja", *m["args"]],
                                         stdout=log, stderr=log, cwd=str(exe.parent), creationflags=NO_WINDOW)
            self.job = tie_to_this_process(self.proc)
        deadline = time.time() + 300
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("The AI runtime stopped while loading the model. See ai/llama-server.log.")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                    if r.status == 200:
                        self.last_used = time.time()
                        return
            except Exception:
                pass
            time.sleep(1)
        raise RuntimeError("The model took too long to load.")

    def stop(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(10)
                except Exception:
                    self.proc.kill()
            self.proc = None

    def _idle_watch(self):
        while True:
            time.sleep(30)
            if self.proc and time.time() - self.last_used > IDLE_STOP:
                self.stop()

    def chat(self, system, user, schema, max_tokens=3000, temperature=.7):
        """One request, with the answer held to a JSON schema (llama.cpp turns it into a grammar)."""
        self.start()
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": temperature, "max_tokens": max_tokens,
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
                "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            out = json.loads(r.read().decode("utf-8"))
        self.last_used = time.time()
        text = out["choices"][0]["message"].get("content") or ""
        if "</think>" in text:
            text = text.split("</think>", 1)[1]
        return json.loads(text[text.find("{"):text.rfind("}") + 1])


# ---------------- the curator, done by the model
SYSTEM = """You are the Curator, a music curator with deep knowledge of recorded music across every era and genre.
You generate "signal" playlists: twelve songs that start beside a seed song and travel outward, ending on far
discoveries the listener wouldn't have found alone, yet which share the thread they respond to in the seed.
Write plainly and specifically, like a friend who knows a lot about music. Only suggest real, released recordings.
Answer only with the JSON asked for."""

IDEAS = {"type": "object", "required": ["thread", "ideas"], "properties": {
    "thread": {"type": "string", "description": "what this listener responds to in the seed, in one sentence"},
    "ideas": {"type": "array", "minItems": 16, "maxItems": 28, "items": {"type": "object",
              "required": ["artist", "title", "distance"], "properties": {
                  "artist": {"type": "string"}, "title": {"type": "string"},
                  "distance": {"type": "string", "enum": ["close", "near", "middle", "far", "very far"]}}}}}}


def choose_schema(n):
    return {"type": "object", "required": ["carrier", "took", "picks"], "properties": {
        "carrier": {"type": "string", "description": "the thread this signal follows, a short phrase"},
        "took": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string"}},
        "picks": {"type": "array", "minItems": 12, "maxItems": 12, "items": {"type": "object",
                  "required": ["n", "score", "why"], "properties": {
                      "n": {"type": "integer", "minimum": 1, "maximum": n},
                      "score": {"type": "number", "minimum": -1, "maximum": 1},
                      "why": {"type": "string"}}}}}}


PLAN = {"type": "object", "required": ["thread", "look_up"], "properties": {
    "thread": {"type": "string", "description": "what this listener responds to in the seed, in one sentence"},
    "look_up": {"type": "array", "maxItems": 3, "items": {"type": "string"},
                "description": "up to 3 web searches that would help you find great songs for this signal"}}}

DIST = {"close": .85, "near": .55, "middle": .2, "far": -.35, "very far": -.75}


def ai_grow(ai, engine_mod, eng, artist, title, brief, taste, exclude, progress, research=None):
    """Grow a signal with the local model. Returns the same shape as Engine.grow, plus the model's words."""
    norm = engine_mod.norm
    progress("Mapping the song's neighbourhood", 5, 100)
    hood = eng.neighbourhood(artist, title)
    seed, A = hood["seed"], hood["A"]
    seed_label = f"{A['name']} — {engine_mod.tidy(seed['title'])}"
    excl = {norm(x) for x in exclude}

    web, similar, answers, thread = "", [], [], ""
    if research:
        progress("Reading about the song", 18, 100)
        web, similar = research.seed_brief(A["name"], engine_mod.tidy(seed["title"]))
    progress("Loading the AI curator", 30, 100)
    ai.start()
    near = ", ".join(a["name"] for a in hood["ring1"][:12])
    known = (f"Seed song: {seed_label}\n"
             f"Artists the catalogue lists beside {A['name']}: {near or 'none known'}\n"
             + (f"\nFrom the web:\n{web}\n" if web else ""))
    if research:
        progress("Deciding what to look up", 36, 100)
        plan = ai.chat(SYSTEM, known + f"\nAbout this listener:\n{brief}\n\nName the thread this listener responds to in the seed "
                       "(one sentence), and write up to 3 web searches that would help you find great, less obvious songs that carry it.",
                       PLAN, max_tokens=600, temperature=.6)
        thread = str(plan.get("thread", "")).strip()
        for q in [str(x).strip() for x in plan.get("look_up", [])][:3]:
            if q:
                progress(f"Looking up: {q[:60]}", 40, 100)
                hits = research.web(q)
                if hits:
                    answers.append(f"Search: {q}\n" + "\n".join(f"- {h}" for h in hits))
    progress("Listening to your taste", 45, 100)
    ask1 = (known + ("\nWhat your searches found:\n" + "\n\n".join(answers) + "\n" if answers else "")
            + (f"\nThe thread: {thread}\n" if thread else "")
            + f"\nAbout this listener:\n{brief}\n\n"
            "First, in one sentence, name the thread: what this listener responds to in the seed, judging by their taste.\n"
            "Then suggest 24 real songs that carry that thread, spread from close to the seed to very far "
            "(other eras, other genres, film scores, classical, jazz, slowcore, anything, as long as the thread holds). "
            "Include at most two songs by the seed's artist, and avoid their most famous hit. "
            "Don't suggest songs the listener already has (listed above).")
    first = ai.chat(SYSTEM, ask1, IDEAS, max_tokens=2500, temperature=.8)

    progress("Checking its ideas exist", 60, 100)
    checked = []
    ideas = list(first.get("ideas", [])[:28])
    # songs listeners of the seed also play (Last.fm), as extra options, closest first
    for k, (a, t, match) in enumerate(similar[:15]):
        ideas.append({"artist": a, "title": t, "distance": "close" if k < 4 else "near" if k < 9 else "middle", "fans": True})
    for idea in ideas:
        a, t = str(idea.get("artist", "")).strip(), str(idea.get("title", "")).strip()
        if not a or not t or norm(f"{a} {t}") in excl:
            continue
        hit = eng.find_seed(a, t)
        if not hit:
            continue
        ha, ht = norm(hit["artist"]["name"]), norm(hit.get("title"))
        if not (norm(a) in ha or ha in norm(a)) or not (norm(t)[:12] in ht or ht[:12] in norm(t)):
            continue                                      # the catalogue has no such song: a made-up suggestion
        checked.append({"artist": hit["artist"]["name"], "aid": hit["artist"]["id"], "title": engine_mod.tidy(hit["title"]),
                        "rank": hit.get("rank", 0), "ring": 3, "pos": 0, "support": 1, "via": "",
                        "facts": {"era": None, "genre": None}, "close": DIST.get(idea.get("distance"), 0), "own": True,
                        "fans": bool(idea.get("fans"))})

    # the options it chooses from: its own checked ideas, then the engine's best candidates
    pool, first_of = {}, {}
    for c in hood["cands"]:                               # the engine's map: one song per artist, every ring
        if c["ring"] == 0 or c["aid"] not in first_of:
            first_of.setdefault(c["aid"], []).append(c)
    spread = [c for cs in first_of.values() for c in cs[:6 if cs[0]["ring"] == 0 else 1]]
    for c in checked + spread:
        k = norm(f"{c['artist']} {c['title']}")
        if k not in pool and k not in excl and k != norm(seed_label.replace(" — ", " ")):
            pool[k] = c
    options = list(pool.values())[:60]
    about = {}
    if research:
        progress("Reading about the artists", 68, 100)
        try:
            research.prefetch([c["artist"] for c in options[:24]])
        except Exception:
            pass
        for c in options[:24]:
            if c["artist"] not in about and c["artist"] != A["name"]:
                txt = research.about_artist(c["artist"], 260)
                about[c["artist"]] = txt.split(". ")[0][:200] if txt else ""
    def tag(c):
        if c.get("fans"):
            return "  (listeners of the seed also play this)"
        return "" if c.get("own") else f"  (catalogue: {['same artist', 'beside it', 'two steps out'][c['ring']]})"
    lines = [f"{i}. {c['artist']} — {c['title']}{tag(c)}" + (f"  [{about[c['artist']]}]" if about.get(c["artist"]) else "")
             for i, c in enumerate(options, 1)]
    progress("Choosing the twelve", 75, 100)
    ask2 = (f"Seed song: {seed_label}\nThe thread: {thread or first.get('thread', '')}\n" + (f"\nFrom the web:\n{web}\n" if web else "")
            + f"\nAbout this listener:\n{brief}\n\n"
            "Options (every one is a real recording):\n" + "\n".join(lines) + "\n\n"
            "Choose the twelve best songs for this signal, by number. Give each a closeness score: 1 is right beside the seed, "
            "-1 the furthest discovery; spread them from about 0.9 down to about -0.8. At most two by the seed's artist, one by "
            "anyone else. For each, write one short sentence on why it's there, about the music itself. "
            "Also give the carrier (the thread, as a short phrase) and 1-3 short lines on what you took from this listener's taste.")
    second = ai.chat(SYSTEM, ask2, choose_schema(len(options)), max_tokens=2500, temperature=.6)

    progress("Putting it together", 92, 100)
    picked, prefer = [], {}
    for p in second.get("picks", []):
        i = int(p.get("n", 0)) - 1
        if 0 <= i < len(options):
            c = dict(options[i])
            c["close"] = max(-.95, min(.95, float(p.get("score", c["close"]))))
            c["why_ai"] = str(p.get("why", "")).strip()
            picked.append(c)
            prefer[norm(f"{c['artist']} {c['title']}")] = 1.0
    # the engine's rules decide in the end: its ladder, strongly favouring the model's picks
    hood2 = dict(hood, cands=picked + [c for c in hood["cands"] if norm(f"{c['artist']} {c['title']}") not in prefer])
    res = eng.choose(hood2, taste, exclude, prefer=prefer)
    for t in res["tracks"]:
        if t.get("why_ai"):
            t["why"] = t["why_ai"]
    res["carrier"] = str(second.get("carrier") or first.get("thread") or res["carrier"]).strip()
    res["took"] = [str(x).strip() for x in second.get("took", []) if str(x).strip()][:3]
    res["thread"] = thread or first.get("thread", "")
    if research and research.read:
        uniq = list(dict.fromkeys(research.read))
        res["took"].append("Read before choosing: " + "; ".join(uniq[:8]) + (f" and {len(uniq) - 8} more." if len(uniq) > 8 else "."))
    res["ai_picks"] = sum(1 for t in res["tracks"] if t.get("why_ai"))
    res["ideas_checked"] = f"{len(checked)} of {len(first.get('ideas', []))}"
    return res
