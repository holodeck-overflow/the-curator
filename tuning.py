"""Self-tuning (step 4): the engine adjusts how much each of its reasons counts, from what you keep and skip.

Every song the engine picks (in a new signal or in Endless play) is written down with the reasons it had:
how well it follows your threads, how close it sounds to the songs you love, whether it matched your words,
whether the artist is one you like, and whether it was the artist's biggest hit. Later, how you treated the
song (a heart or thumbs up, playing it to the end and coming back, or a thumbs down, removing it, skipping it
early) says whether those reasons were right. Reasons that keep going with songs you like count for more;
reasons that keep going with songs you skip count for less. Each change is small until there's enough
evidence, and stays within a range, so one odd week can't throw the engine off.
"""
import json
import math
import os
import re
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

# name: (what it's called, default weight, what it means)
FEATURES = {
    "thread": ("Your threads", .15, "how well a song follows the threads learned from songs you love"),
    "sound": ("How it sounds", .20, "how close a song sounds to the songs you love (needs listening set up on the PC)"),
    "lean": ("Your words", .45, "how well a song matches a feeling you typed, such as 'rainy and slow'"),
    "liked": ("Artists you like", .12, "a small push for artists you've hearted before"),
    "hit": ("Skipping the biggest hit", .08, "steering past an artist's most famous song"),
}
DEFAULTS = {k: v[1] for k, v in FEATURES.items()}
LOW, HIGH = .4, 2.5          # a weight stays between 0.4x and 2.5x its default
MIN_EACH = 5                 # at least this many liked and this many skipped songs with the reason measured
STRENGTH = .7


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


class Tuner:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        self.picks_path = self.dir / "picks.jsonl"
        self.state_path = self.dir / "tuning.json"
        self.lock = threading.Lock()
        try:
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}

    # ----- what the engine uses
    def weights(self):
        w = dict(DEFAULTS)
        if self.state.get("on", True):
            w.update({k: v for k, v in (self.state.get("weights") or {}).items() if k in w})
        return w

    def set_on(self, on):
        self.state["on"] = bool(on)
        self._save()

    # ----- writing picks down
    def record(self, tracks, where, kind="signal"):
        """tracks: the engine's chosen candidates (with tscore, sound, lean, bonus...)."""
        ts = datetime.now().isoformat(timespec="seconds")
        rows = []
        for c in tracks:
            label = c.get("label") or f"{c.get('artist', '')} — {c.get('title', '')}"
            rows.append({"ts": ts, "kind": kind, "where": where, "label": label, "key": norm(label),
                         "close": round(float(c.get("close") or 0), 3),
                         "thread": round(float(c.get("tscore") or 0), 3),
                         "sound": round(float(c["sound"]), 3) if c.get("sound") is not None else None,
                         "lean": round(float(c["lean"]), 3) if c.get("lean") is not None else None,
                         "liked": 1 if c.get("liked") else 0,
                         "hit": 1 if (c.get("ring") == 0 and c.get("pos") == 0) or (c.get("ring") in (1, 2) and c.get("nth", 0) == 0) else 0})
        with self.lock:
            with open(self.picks_path, "a", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def picks(self):
        try:
            with open(self.picks_path, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip().startswith("{")]
        except (OSError, ValueError):
            return []

    def merge(self, rows):
        """Picks written down on another device (Wi-Fi sync): add the ones this device doesn't have."""
        with self.lock:
            mine = self.picks()
            have = {(r.get("ts"), r.get("key"), r.get("kind")) for r in mine}
            new = [r for r in rows if isinstance(r, dict) and r.get("key") and (r.get("ts"), r.get("key"), r.get("kind")) not in have]
            if new:
                allr = sorted(mine + new, key=lambda r: str(r.get("ts")))
                tmp = self.picks_path.with_suffix(".tmp")
                tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in allr), encoding="utf-8")
                os.replace(tmp, self.picks_path)
        return len(new)

    # ----- learning
    @staticmethod
    def outcome(track, st):
        """+1 you liked it, -1 you didn't, 0 no verdict yet."""
        if track.get("feel") in ("love", "up") or st.get("returns") or (st.get("complete", 0) >= 2 and not st.get("skips")):
            return 1
        if track.get("feel") == "down" or track.get("removed"):
            return -1
        if st.get("skips", 0) >= 1 and not st.get("complete") and (st.get("skipAt") or {}).get("intro", 0) + st.get("early", 0) >= 1:
            return -1
        if st.get("skips", 0) >= 2 and not st.get("complete"):
            return -1
        return 0

    def learn(self, tracks_by_key, song_stats):
        """tracks_by_key: norm(label) -> track dict (feel, removed, id); song_stats: id -> listening stats."""
        rows = self.picks()
        latest = {}
        for r in rows:                                     # the most recent pick of each song
            latest[r["key"]] = r
        judged = []
        for key, r in latest.items():
            t = tracks_by_key.get(key)
            if not t:
                continue
            o = self.outcome(t, song_stats.get(t.get("id"), {}))
            if o:
                judged.append((r, o, t))
        good = sum(1 for _, o, _ in judged if o > 0)
        bad = sum(1 for _, o, _ in judged if o < 0)
        weights, notes = {}, {}
        for f, (name, default, _) in FEATURES.items():
            g = [r[f] for r, o, _ in judged if o > 0 and r.get(f) is not None]
            b = [r[f] for r, o, _ in judged if o < 0 and r.get(f) is not None]
            if len(g) < MIN_EACH or len(b) < MIN_EACH:
                notes[f] = {"n_good": len(g), "n_bad": len(b), "effect": None,
                            "say": f"Waiting for more evidence ({len(g)} liked, {len(b)} skipped songs measured; needs {MIN_EACH} of each)."}
                continue
            mg, mb = sum(g) / len(g), sum(b) / len(b)
            var = (sum((x - mg) ** 2 for x in g) + sum((x - mb) ** 2 for x in b)) / max(1, len(g) + len(b) - 2)
            sd = math.sqrt(var) or .25
            d = max(-2.0, min(2.0, (mg - mb) / sd))           # how far apart liked and skipped songs sit on this reason
            n = min(len(g), len(b))
            shrink = n / (n + 20)                             # little evidence: little change
            sign = -1 if f == "hit" else 1                    # "hit" is a penalty: liked hits make it smaller
            mult = max(LOW, min(HIGH, math.exp(sign * STRENGTH * d * shrink)))
            weights[f] = round(default * mult, 4)
            if abs(mult - 1) < .08:
                say = "About right as it is: liked and skipped songs don't differ much here."
            elif f == "hit":
                say = ("You tend to like an artist's biggest hit, so the engine avoids it less." if mult < 1 else
                       "Biggest hits tend to get skipped, so the engine steers past them more.")
            else:
                say = (f"Songs high on this were liked more often, so it counts {mult:.1f}x as much." if mult > 1 else
                       f"Songs high on this were skipped more often, so it counts {mult:.1f}x as much.")
            notes[f] = {"n_good": len(g), "n_bad": len(b), "effect": round(d, 2), "mult": round(mult, 2), "say": say}
        self.state.update(weights=weights, notes=notes, good=good, bad=bad, picks=len(rows),
                          judged=len(judged), updated=datetime.now().isoformat(timespec="seconds"))
        self._save()
        return self.state

    # ----- what sound changed in each signal
    def note_run(self, run):
        runs = self.state.setdefault("runs", [])
        runs.append(dict(run, ts=datetime.now().isoformat(timespec="seconds")))
        del runs[:-20]
        self._save()

    def view(self):
        w = self.weights()
        rows = []
        for f, (name, default, what) in FEATURES.items():
            n = (self.state.get("notes") or {}).get(f) or {}
            rows.append({"key": f, "name": name, "what": what, "default": default, "now": w[f],
                         "mult": round(w[f] / default, 2), "say": n.get("say") or "Not tuned yet.",
                         "n_good": n.get("n_good", 0), "n_bad": n.get("n_bad", 0)})
        return {"on": self.state.get("on", True), "features": rows, "good": self.state.get("good", 0),
                "bad": self.state.get("bad", 0), "picks": self.state.get("picks", len(self.picks())),
                "judged": self.state.get("judged", 0), "updated": self.state.get("updated", ""),
                "runs": list(reversed(self.state.get("runs") or []))}

    def _save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.state_path)


def project(points):
    """Two-dimensional map of sound vectors (principal components, by power iteration; no numpy needed)."""
    if len(points) < 3:
        return [(0.0, 0.0) for _ in points]
    dim = len(points[0])
    mu = [sum(p[i] for p in points) / len(points) for i in range(dim)]
    sd = [math.sqrt(sum((p[i] - mu[i]) ** 2 for p in points) / len(points)) or 1 for i in range(dim)]
    X = [[(p[i] - mu[i]) / sd[i] for i in range(dim)] for p in points]

    C = [[sum(r[i] * r[j] for r in X) / len(X) for j in range(dim)] for i in range(dim)]   # covariance, once

    def top(avoid=None):
        v = [1.0 + .1 * i for i in range(dim)]
        for _ in range(100):
            s = [sum(C[i][j] * v[j] for j in range(dim)) for i in range(dim)]
            if avoid:
                dot = sum(x * y for x, y in zip(s, avoid))
                s = [x - dot * y for x, y in zip(s, avoid)]
            n = math.sqrt(sum(x * x for x in s)) or 1
            v = [x / n for x in s]
        return v
    a = top()
    b = top(a)
    return [(round(sum(r[i] * a[i] for i in range(dim)), 3), round(sum(r[i] * b[i] for i in range(dim)), 3)) for r in X]
