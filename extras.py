"""Smaller things the player asks the curator for: what you played lately and a summary of it, each song's
volume level (for even volume), playlists as share codes for friends, and scrobbling to Last.fm.

Kept apart from server.py so it stays readable; server.py wires these to /api/… addresses.
"""
import base64
import hashlib
import json

import store
import re
import threading
import time
import urllib.parse
import urllib.request
import zlib
from collections import Counter
from datetime import datetime, timedelta

from net import UA, urlopen


# ---------------- recently played, and a summary
def recent(listens, n=60):
    """The songs you played most recently, newest first, each once."""
    out, seen = [], set()
    for r in reversed(listens):
        if r.get("event") not in ("play", "complete", "leave") or not r.get("id") or r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append({"id": r["id"], "label": r.get("label", ""), "file": r.get("file", ""), "ts": r.get("ts", "")})
        if len(out) >= n:
            break
    return out


def summary(listens, period="month"):
    """Plays, time, top songs and artists, for this month, this year or ever."""
    now = datetime.now()
    start = {"month": now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
             "year": now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)}.get(period)
    rows = []
    for r in listens:
        try:
            ts = datetime.fromisoformat(r.get("ts", ""))
        except ValueError:
            continue
        if start is None or ts >= start:
            rows.append((ts, r))
    plays = [r for _, r in rows if r.get("event") == "play"]
    minutes = sum((r.get("listened") or 0) for _, r in rows if r.get("event") in ("complete", "leave", "next", "skip")) / 60
    songs = Counter(r.get("label", "") for r in plays)
    artists = Counter(r.get("label", "").split(" — ")[0] for r in plays if " — " in r.get("label", ""))
    hours = Counter(ts.hour for ts, r in rows if r.get("event") == "play")
    days = {ts.date() for ts, _ in rows}
    skips = sum(1 for _, r in rows if r.get("event") == "skip")
    when = None
    if hours:
        h = hours.most_common(1)[0][0]
        when = "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "late at night"
    label = {"month": now.strftime("%B %Y"), "year": str(now.year)}.get(period, "All time")
    return {"period": period, "label": label, "plays": len(plays), "hours": round(minutes / 60, 1), "minutes": round(minutes),
            "songs": len(songs), "days": len(days), "skips": skips, "when": when,
            "topSongs": [{"label": l, "plays": n} for l, n in songs.most_common(5)],
            "topArtists": [{"name": a, "plays": n} for a, n in artists.most_common(5)]}


def year_review(listens, year, signals=()):
    """A year in listening, from the raw log: what was counted is said plainly, nothing is smoothed over."""
    rows = []
    first_seen = {}
    for r in listens:
        try:
            ts = datetime.fromisoformat(r.get("ts", ""))
        except ValueError:
            continue
        artist = r.get("label", "").split(" — ")[0] if " — " in r.get("label", "") else ""
        if artist and r.get("event") == "play":
            first_seen.setdefault(artist, ts.year)
        if ts.year == year:
            rows.append((ts, r))
    plays = [(ts, r) for ts, r in rows if r.get("event") == "play"]
    done = [r for _, r in rows if r.get("event") == "complete"]
    skips = [r for _, r in rows if r.get("event") == "skip"]
    secs = sum((r.get("listened") or 0) for _, r in rows if r.get("event") in ("complete", "leave", "next", "skip"))
    songs = Counter(r.get("label", "") for _, r in plays)
    by_artist_min = Counter()
    for _, r in rows:
        if r.get("event") in ("complete", "leave", "next", "skip") and " — " in r.get("label", ""):
            by_artist_min[r["label"].split(" — ")[0]] += (r.get("listened") or 0) / 60
    artists = {r.get("label", "").split(" — ")[0] for _, r in plays if " — " in r.get("label", "")}
    new_artists = sorted(a for a in artists if first_seen.get(a) == year)
    skip_n = Counter(r.get("label", "") for r in skips)
    most_skipped = [{"label": l, "skips": n, "plays": songs.get(l, 0)} for l, n in skip_n.most_common(20)
                    if n >= 2][:5]
    days = sorted({ts.date() for ts, _ in plays})
    streak = best = 0
    for i, d in enumerate(days):
        streak = streak + 1 if i and (d - days[i - 1]).days == 1 else 1
        best = max(best, streak)
    months = [{"m": m, "plays": 0, "minutes": 0} for m in range(1, 13)]
    for ts, r in rows:
        if r.get("event") == "play":
            months[ts.month - 1]["plays"] += 1
        if r.get("event") in ("complete", "leave", "next", "skip"):
            months[ts.month - 1]["minutes"] += round((r.get("listened") or 0) / 60)
    hours = Counter(ts.hour for ts, _ in plays)
    weekday = Counter(ts.strftime("%A") for ts, _ in plays)
    made = [s for s in signals if str(s.get("created", "")).startswith(str(year))]
    return {"year": year, "plays": len(plays), "finished": len(done), "skips": len(skips),
            "hours": round(secs / 3600, 1), "days": len(days), "streak": best,
            "songs": len(songs), "artists": len(artists), "newArtists": len(new_artists), "newArtistNames": new_artists[:12],
            "topSongs": [{"label": l, "plays": n} for l, n in songs.most_common(10)],
            "topArtists": [{"name": a, "minutes": round(m)} for a, m in by_artist_min.most_common(10)],
            "mostSkipped": most_skipped, "months": months,
            "hour": hours.most_common(1)[0][0] if hours else None, "weekday": weekday.most_common(1)[0][0] if weekday else None,
            "signalsMade": len(made),
            "first": f"{rows[0][0].day} {rows[0][0].strftime('%B')}" if rows else None,
            "counting": "A play is counted when you listen to half a song or four minutes, as Last.fm does; skips are presses "
                        "of Skip; hours are the time actually heard. Private listening isn't recorded, so it isn't here."}


# ---------------- even volume: each song's level, measured once by the player
class Gains:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()

    def all(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def set(self, vid, gain):
        if not re.fullmatch(r"[\w-]{11}", str(vid or "")):
            raise ValueError("Unknown song")
        g = max(.2, min(1.0, float(gain)))
        with self.lock:
            d = self.all()
            d[vid] = round(g, 3)
            store.write_json(self.path, d, indent=None, keep=False)
        return {"id": vid, "gain": d[vid]}


# ---------------- share codes: a playlist as a piece of text a friend can paste in
PREFIX = "curator1:"      # the older, longer codes (still readable)
PREFIX2 = "curator2:"     # name + the songs' video ids packed as bytes; titles are looked up when it's imported


def _pack_id(vid):
    raw = base64.urlsafe_b64decode(vid + "=")
    if len(raw) != 8 or base64.urlsafe_b64encode(raw).decode("ascii")[:11] != vid:
        raise ValueError(vid)
    return raw


def share_code(sig, full=False):
    """The name and the songs' video ids, nothing else (8 bytes a song): short enough to paste in a message.
    full=True keeps the titles too (sent straight to a nearby device, where length doesn't matter)."""
    ids = [t["id"] for t in sig["tracks"] if not t.get("removed") and not t.get("pending")]
    title = str(sig["title"] or "")[:40].encode("utf-8")[:60]
    try:
        if full:
            raise ValueError("full")
        raw = bytes([len(title)]) + title + b"".join(_pack_id(i) for i in ids)
        return PREFIX2 + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    except Exception:
        data = {"t": sig["title"], "r": [[t["id"], t["label"]] for t in sig["tracks"]
                                          if not t.get("removed") and not t.get("pending")]}
        raw = zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
        return PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def read_code(code):
    code = re.sub(r"\s+", "", str(code or ""))
    if code.startswith(PREFIX2):
        body = code[len(PREFIX2):]
        try:
            raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
            n = raw[0]
            title = raw[1:1 + n].decode("utf-8")
            rest = raw[1 + n:]
            ids = [base64.urlsafe_b64encode(rest[i:i + 8]).decode("ascii")[:11] for i in range(0, len(rest) - 7, 8)]
        except Exception:
            raise ValueError("That share code is incomplete. Ask for it again, and copy all of it.")
        if not ids:
            raise ValueError("There are no songs in that share code.")
        return {"title": title or "Shared playlist", "source": "", "sourceId": "", "carrier": "", "needs_labels": True,
                "tracks": [{"id": i, "artist": "", "title": "", "score": 0.0, "why": ""} for i in ids]}
    if not code.startswith(PREFIX):
        raise ValueError("That isn't a Curator share code (it starts with curator2:).")
    body = code[len(PREFIX):]
    try:
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))).decode("utf-8"))
    except Exception:
        raise ValueError("That share code is incomplete. Ask for it again, and copy all of it.")
    tracks = []
    for row in data.get("r") or []:
        vid, label, score, why = (row + [None, None, None, None])[:4]
        if re.fullmatch(r"[\w-]{11}", str(vid or "")) and label:
            artist, _, title = str(label).partition(" — ")
            tracks.append({"id": vid, "artist": artist if title else "", "title": title or artist,
                           "score": float(score) if isinstance(score, (int, float)) else 0.0,
                           "why": str(why or "")[:300]})
    if not tracks:
        raise ValueError("There are no songs in that share code.")
    return {"title": str(data.get("t") or "Shared playlist")[:80], "source": str(data.get("s") or "")[:200],
            "sourceId": str(data.get("i") or ""), "carrier": str(data.get("c") or "")[:200], "tracks": tracks}


def fill_labels(tracks, lookup=None):
    """Titles for songs that came as bare video ids: YouTube's own title lookup, a few at a time."""
    from concurrent.futures import ThreadPoolExecutor

    def one(t):
        try:
            if lookup:
                return lookup(t["id"])
            url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
                "https://www.youtube.com/watch?v=" + t["id"], safe="")
            with urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=8) as r:
                d = json.loads(r.read().decode("utf-8"))
            return d.get("author_name", ""), d.get("title", "")
        except Exception:
            return "", ""

    with ThreadPoolExecutor(6) as ex:
        found = list(ex.map(one, tracks))
    for i, (t, (artist, title)) in enumerate(zip(tracks, found), 1):
        artist = re.sub(r"\s*-\s*Topic$", "", artist or "")
        if title and artist and artist.lower() not in title.lower():
            t["artist"], t["title"] = artist, title
        else:
            a, _, ti = (title or "").partition(" - ")
            t["artist"], t["title"] = (a, ti) if ti else ("", title or f"Shared song {i}")
    return tracks


# ---------------- Last.fm: now playing, and scrobbles of songs you listened to
API = "https://ws.audioscrobbler.com/2.0/"


class LastFM:
    """Scrobbles with your own Last.fm API key and secret. Songs count when the player says you've heard half
    or four minutes of them (its 'play' event, Last.fm's own rule). Failed scrobbles wait in a queue."""

    def __init__(self, settings, save, queue_path):
        self.settings, self.save, self.queue_path = settings, save, queue_path
        self.lock = threading.Lock()

    def _keys(self):
        s = self.settings()
        return s.get("lastfm_key", ""), s.get("lastfm_secret", ""), s.get("lastfm_session", "")

    def status(self):
        key, secret, sk = self._keys()
        s = self.settings()
        return {"key": bool(key), "secret": bool(secret), "connected": bool(sk), "user": s.get("lastfm_user", ""),
                "pending": bool(s.get("lastfm_token")), "queued": len(self._queue())}

    def _call(self, method, params, signed=True, post=False):
        key, secret, _ = self._keys()
        if not key or (signed and not secret):
            raise ValueError("Add your Last.fm API key and shared secret first.")
        p = dict(params, method=method, api_key=key)
        if signed:
            p["api_sig"] = hashlib.md5(("".join(k + str(p[k]) for k in sorted(p)) + secret).encode("utf-8")).hexdigest()
        p["format"] = "json"
        data = urllib.parse.urlencode(p).encode("utf-8")
        req = urllib.request.Request(API if post else API + "?" + data.decode(), data=data if post else None,
                                     headers={"User-Agent": UA})
        with urlopen(req, timeout=15) as r:
            out = json.loads(r.read().decode("utf-8"))
        if isinstance(out, dict) and out.get("error"):
            raise ValueError(out.get("message") or f"Last.fm error {out['error']}")
        return out

    def connect(self):
        """Step 1: a token, and the page where you allow The Curator to scrobble."""
        tok = self._call("auth.getToken", {})["token"]
        self.save(lastfm_token=tok)
        key = self._keys()[0]
        return {"url": f"https://www.last.fm/api/auth/?api_key={key}&token={tok}"}

    def finish(self):
        """Step 2, after you've allowed it: the session that lets it scrobble from now on."""
        tok = self.settings().get("lastfm_token", "")
        if not tok:
            raise ValueError("Start with Connect first.")
        sess = self._call("auth.getSession", {"token": tok})["session"]
        self.save(lastfm_session=sess["key"], lastfm_user=sess.get("name", ""), lastfm_token="")
        return self.status()

    def disconnect(self):
        self.save(lastfm_session="", lastfm_user="", lastfm_token="")
        return self.status()

    @staticmethod
    def _split(label):
        artist, _, title = str(label or "").partition(" — ")
        return (artist.strip(), title.strip()) if title else ("", "")

    def now_playing(self, label, duration=None):
        if not self._keys()[2]:
            return
        artist, title = self._split(label)
        if not artist:
            return
        p = {"artist": artist, "track": title, "sk": self._keys()[2]}
        if duration:
            p["duration"] = int(duration)
        threading.Thread(target=self._quiet, args=("track.updateNowPlaying", p), daemon=True).start()

    def _quiet(self, method, p):
        try:
            self._call(method, p, post=True)
        except Exception:
            pass

    def scrobble(self, label, started, duration=None):
        if not self._keys()[2]:
            return
        artist, title = self._split(label)
        if not artist:
            return
        item = {"artist": artist, "track": title, "timestamp": int(started)}
        if duration:
            item["duration"] = int(duration)
        threading.Thread(target=self._send, args=(item,), daemon=True).start()

    def _queue(self):
        try:
            return json.loads(self.queue_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _send(self, item):
        with self.lock:
            batch = (self._queue() + [item])[-500:]     # anything that failed before goes too (Last.fm takes 50 at a time)
            sent = 0
            try:
                for i in range(0, len(batch), 50):
                    chunk = batch[i:i + 50]
                    p = {"sk": self._keys()[2]}
                    for n, it in enumerate(chunk):
                        for k, v in it.items():
                            p[f"{k}[{n}]"] = v
                    self._call("track.scrobble", p, post=True)
                    sent = i + len(chunk)
            except Exception:
                pass
            left = batch[sent:]
            try:
                store.write_json(self.queue_path, left, indent=None, keep=False)
            except OSError:
                pass
